import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from fastapi import HTTPException

import app.crud as crud
from app.crud import next_turn_logic

@pytest.mark.asyncio
async def test_next_turn_logic_auto_forces_random_discard_and_draw():
    game_id = 1
    current_player_id = 10
    next_player_id = 11

    # Mock Game
    game = MagicMock()
    game.game_id = game_id
    game.state = "in_progress"
    game.turn_player_id = current_player_id

    # 6 cartas en mano antes (todas sin descartar)
    hand_cards = []
    for i in range(6):
        c = MagicMock()
        c.card_id = 100 + i
        c.game_id = game_id
        c.player_id = current_player_id
        c.discarded = False
        c.card_type = "detective"
        c.description = str(i)
        hand_cards.append(c)

    # Carta que se descartará (forzamos random.choice)
    forced_card = hand_cards[2]

    # Después del descarte quedan 5 (quitamos forced_card)
    remaining_after_discard = [c for c in hand_cards if c is not forced_card]

    # Queries side_effect en orden:
    # 1) Game
    q_game_initial = MagicMock()
    q_game_initial.filter.return_value.first.return_value = game
    # 2) Hand (6 cartas)
    q_hand_initial = MagicMock()
    q_hand_initial.filter.return_value.all.return_value = hand_cards
    # 3) max_pos (None -> empieza en 1)
    q_max_pos = MagicMock()
    q_max_pos.filter.return_value.order_by.return_value.first.return_value = None
    # 4) deck_row para la carta forzada (existe)
    deck_row = MagicMock()
    deck_row.position_regular = 5
    deck_row.position_draft = None
    deck_row.draft = False
    deck_row.taken = True
    deck_row.discarded = False
    q_deck_row = MagicMock()
    q_deck_row.filter.return_value.order_by.return_value.first.return_value = deck_row
    # 5) discarded_cards_all (tras descartar; sólo esa carta)
    q_discarded_list = MagicMock()
    q_discarded_list.join.return_value.filter.return_value.order_by.return_value.all.return_value = [forced_card]
    # 6) remaining_hand (5 cartas)
    q_remaining_hand = MagicMock()
    q_remaining_hand.filter.return_value.all.return_value = remaining_after_discard
    # 7) Turn order (para get_turn_order se parchea directamente, no query)
    # 8) Game otra vez para set turn_player_id (reuse q_game_update)
    q_game_update = MagicMock()
    q_game_update.filter.return_value.first.return_value = game

    # Encadenar side_effect
    mock_db = MagicMock()
    mock_db.query.side_effect = [
        q_game_initial,      # game
        q_hand_initial,      # hand
        q_max_pos,           # max_pos descarte
        q_deck_row,          # deck_row carta descartada
        q_discarded_list,    # lista descartes
        q_remaining_hand,    # mano tras descarte
        q_game_update,       # game (para actualizar turno)
    ]

    # Parchar get_turn_order y robar_logic (debe llamarse después de forzar descarte)
    with patch.object(crud, "get_turn_order", return_value=[current_player_id, next_player_id]), \
         patch.object(crud, "robar_logic", new=AsyncMock()) as mock_robar, \
         patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast, \
         patch("random.choice", return_value=forced_card):
        res = await next_turn_logic(game_id, mock_db, auto=True)

    # Resultado turno
    assert res["new_turn_player_id"] == next_player_id
    assert res["game_id"] == game_id

    # Carta forzada descartada
    assert forced_card.discarded is True
    assert forced_card.player_id is None
    # Se llamó a robar (porque después del descarte había 5)
    mock_robar.assert_awaited()

    # Broadcasts: debe existir jugador_descarta y cambio_de_turno
    titles = [c.args[0]["titulo"] for c in mock_broadcast.await_args_list if isinstance(c.args[0], dict)]
    assert "jugador_descarta" in titles
    assert "cambio_de_turno" in titles

@pytest.mark.asyncio
async def test_next_turn_logic_auto_only_draws_when_hand_less_than_full():
    game_id = 2
    current_player_id = 20
    next_player_id = 21

    game = MagicMock()
    game.game_id = game_id
    game.state = "in_progress"
    game.turn_player_id = current_player_id

    # Mano con 5 cartas
    hand_cards = []
    for i in range(5):
        c = MagicMock()
        c.card_id = 200 + i
        c.game_id = game_id
        c.player_id = current_player_id
        c.discarded = False
        c.card_type = "event"
        c.description = f"E{i}"
        hand_cards.append(c)

    # Queries:
    q_game_initial = MagicMock()
    q_game_initial.filter.return_value.first.return_value = game
    q_hand_initial = MagicMock()
    q_hand_initial.filter.return_value.all.return_value = hand_cards
    # No descarte → se salta toda la rama hasta el turn update
    q_game_update = MagicMock()
    q_game_update.filter.return_value.first.return_value = game

    mock_db = MagicMock()
    mock_db.query.side_effect = [
        q_game_initial,   # game
        q_hand_initial,   # hand (5)
        q_game_update,    # game para actualizar turno
    ]

    with patch.object(crud, "get_turn_order", return_value=[current_player_id, next_player_id]), \
         patch.object(crud, "robar_logic", new=AsyncMock()) as mock_robar, \
         patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        res = await next_turn_logic(game_id, mock_db, auto=True)

    assert res["new_turn_player_id"] == next_player_id
    mock_robar.assert_awaited()
    titles = [c.args[0]["titulo"] for c in mock_broadcast.await_args_list if isinstance(c.args[0], dict)]
    # No debe haber descarte forzado
    assert "jugador_descarta" not in titles
    assert "cambio_de_turno" in titles

@pytest.mark.asyncio
async def test_next_turn_logic_auto_no_game_exits_with_404():
    mock_db = MagicMock()
    # Primera query devuelve None → 404
    q_game_none = MagicMock()
    q_game_none.filter.return_value.first.return_value = None
    mock_db.query.side_effect = [q_game_none]

    with patch("app.crud.manager.broadcast", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await next_turn_logic(999, mock_db, auto=True)
    assert exc.value.status_code == 404