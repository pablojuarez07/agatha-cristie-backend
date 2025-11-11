import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.crud import robar_draft_logic
from app.models import Card, Deck, Player, Game


@pytest.mark.asyncio
async def test_robar_draft_success_preserves_position_and_replaces_from_regular_and_broadcasts():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id = 101, 202
    # Tres cartas en draft: posiciones 1,2,3
    draft_decks = [MagicMock(spec=Deck) for _ in range(3)]
    draft_cards = [MagicMock(spec=Card) for _ in range(3)]
    for pos, (d, c) in enumerate(zip(draft_decks, draft_cards), start=1):
        d.game_id = game_id
        d.card_id = 1000 + pos
        d.position_draft = pos
        d.draft = True
        d.taken = False
        d.discarded = False
        d.position_regular = None
        c.card_id = d.card_id
        c.game_id = game_id
        c.player_id = None
        c.discarded = False
        c.card_type = "detective"
        c.description = f"D{pos}"

    # Seleccionamos la carta en posición 2
    selected_card = draft_cards[1]
    selected_deck = draft_decks[1]
    selected_id = selected_card.card_id

    # Siguiente carta del mazo regular (para reemplazar en pos=2)
    next_regular_deck = MagicMock(spec=Deck)
    next_regular_deck.game_id = game_id
    next_regular_deck.card_id = 7777
    next_regular_deck.position_regular = 5
    next_regular_deck.discarded = False
    next_regular_deck.taken = False
    next_regular_deck.draft = False

    next_regular_card = MagicMock(spec=Card)
    next_regular_card.card_id = next_regular_deck.card_id
    next_regular_card.game_id = game_id
    next_regular_card.player_id = None
    next_regular_card.discarded = False
    next_regular_card.card_type = "detective"
    next_regular_card.description = "NR"

    # Mano actual del jugador: 5 cartas
    hand_before = [MagicMock(spec=Card) for _ in range(5)]
    for i, c in enumerate(hand_before, start=1):
        c.card_id = 2000 + i
        c.game_id = game_id
        c.player_id = player_id
        c.discarded = False
        c.card_type = "detective"
        c.description = f"H{i}"

    # Mano luego de robar: 6 cartas (agregamos la seleccionada)
    hand_after = hand_before + [selected_card]

    # Query 0: Game en progreso y turno del jugador
    q_game = MagicMock()
    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.state = "in_progress"
    game.turn_player_id = player_id
    q_game.filter.return_value.first.return_value = game

    # Query 1: current_hand
    q_current_hand = MagicMock()
    q_current_hand.filter.return_value.all.return_value = hand_before

    # Query 2: draft_card (Card join Deck, first)
    q_draft_card = MagicMock()
    (
        q_draft_card.join.return_value
        .filter.return_value
        .first
    ).return_value = selected_card

    # Query 3: deck_row de la carta seleccionada (Deck, first)
    q_deck_row = MagicMock()
    q_deck_row.filter.return_value.first.return_value = selected_deck

    # Query 4: next_regular (Deck order_by asc first)
    q_next_regular = MagicMock()
    (
        q_next_regular.filter.return_value
        .order_by.return_value
        .first
    ).return_value = next_regular_deck

    # Query 5: draft_cards join para respuesta (Card join Deck, order_by position_draft asc, all)
    q_draft_join_resp = MagicMock()
    base_q = (
        q_draft_join_resp.join.return_value
        .filter.return_value
    )
    # Soporta ambas variantes: con y sin order_by()
    base_q.all.return_value = [draft_cards[0], next_regular_card, draft_cards[2]]
    base_q.order_by.return_value.all.return_value = [draft_cards[0], next_regular_card, draft_cards[2]]

    # Query 6: updated_hand (Card filter all)
    q_updated_hand = MagicMock()
    q_updated_hand.filter.return_value.all.return_value = hand_after

    # Orden de llamadas (incluye validación de turno al inicio)
    mock_db.query.side_effect = [
        q_game,            # 0
        q_current_hand,    # 1
        q_draft_card,      # 2
        q_deck_row,        # 3
        q_next_regular,    # 4
        q_draft_join_resp, # 5
        q_updated_hand     # 6
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.crud.GameService.remaining_cards", return_value=10):
        # Act
        res = await robar_draft_logic({
            "player_id": player_id,
            "game_id": game_id,
            "card_id": selected_id
        }, mock_db)

    # Assert: carta seleccionada asignada al jugador
    assert selected_card.player_id == player_id
    # Se libera su deck_row del draft y se marca tomada
    assert selected_deck.draft is False
    assert selected_deck.taken is True
    assert selected_deck.position_draft is None

    # La carta de reemplazo pasa al draft en la misma posición (2)
    assert next_regular_deck.draft is True
    assert next_regular_deck.position_regular is None
    assert next_regular_deck.position_draft == 2

    # Commit realizado
    mock_db.commit.assert_called()

    # Respuesta coherente
    assert res["player_id"] == player_id and res["game_id"] == game_id
    assert isinstance(res["draft_cards"], list) and len(res["draft_cards"]) == 3
    # Orden por position_draft preservado: [pos1, pos2 (reemplazo), pos3]
    assert [d["card_id"] for d in res["draft_cards"]] == [
        draft_cards[0].card_id, next_regular_card.card_id, draft_cards[2].card_id
    ]
    assert isinstance(res["player_hand"], list) and len(res["player_hand"]) == 6

    # Broadcasts: jugador_repone y robar_draft
    payloads = [c.args[0] for c in getattr(bcast, "await_args_list", [])]
    titles = [p.get("titulo") for p in payloads if isinstance(p, dict)]
    assert "jugador_repone" in titles and "robar_draft" in titles

    rd = [p for p in payloads if p.get("titulo") == "robar_draft"][-1]
    assert rd["datos"]["game_id"] == game_id
    assert [d["card_id"] for d in rd["datos"]["draft_cards"]] == [
        draft_cards[0].card_id, next_regular_card.card_id, draft_cards[2].card_id
    ]


@pytest.mark.asyncio
async def test_robar_draft_rejects_when_hand_full():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id = 1, 2

    # Game en progreso y turno del jugador
    q_game = MagicMock()
    game = MagicMock(spec=Game)
    game.state = "in_progress"
    game.turn_player_id = player_id
    q_game.filter.return_value.first.return_value = game

    # Mano con 6 cartas
    q_hand = MagicMock()
    q_hand.filter.return_value.all.return_value = [MagicMock(spec=Card) for _ in range(6)]

    mock_db.query.side_effect = [q_game, q_hand]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast:
        with pytest.raises(Exception) as excinfo:
            await robar_draft_logic({"player_id": player_id, "game_id": game_id, "card_id": 999}, mock_db)

    assert "400" in str(excinfo.value) or "mano del jugador está completa" in str(excinfo.value).lower()
    mock_db.commit.assert_not_called()
    assert getattr(bcast, "await_args_list", []) == []


@pytest.mark.asyncio
async def test_robar_draft_card_not_in_draft_404():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, card_id = 1, 2, 999

    # Game ok y turno del jugador
    q_game = MagicMock()
    game = MagicMock(spec=Game)
    game.state = "in_progress"
    game.turn_player_id = player_id
    q_game.filter.return_value.first.return_value = game

    # Mano < 6
    q_hand = MagicMock()
    q_hand.filter.return_value.all.return_value = []

    # draft_card first -> None
    q_draft = MagicMock()
    (
        q_draft.join.return_value
        .filter.return_value
        .first
    ).return_value = None

    mock_db.query.side_effect = [q_game, q_hand, q_draft]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(Exception) as excinfo:
            await robar_draft_logic({"player_id": player_id, "game_id": game_id, "card_id": card_id}, mock_db)

    assert "404" in str(excinfo.value) or "no encontrada en el draft" in str(excinfo.value).lower()
    mock_db.commit.assert_not_called()
    assert getattr(b, "await_args_list", []) == []


@pytest.mark.asyncio
async def test_robar_draft_missing_deck_row_for_selected_card_404():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, card_id = 5, 6, 700

    # Game en progreso y turno del jugador
    q_game = MagicMock()
    game = MagicMock(spec=Game)
    game.state = "in_progress"
    game.turn_player_id = player_id
    q_game.filter.return_value.first.return_value = game

    # Mano < 6
    q_hand = MagicMock()
    q_hand.filter.return_value.all.return_value = [MagicMock(spec=Card)]

    # draft_card existe
    draft_card = MagicMock(spec=Card)
    draft_card.card_id = card_id
    draft_card.game_id = game_id
    draft_card.player_id = None
    draft_card.discarded = False

    q_draft = MagicMock()
    (
        q_draft.join.return_value
        .filter.return_value
        .first
    ).return_value = draft_card

    # deck_row missing
    q_deck = MagicMock()
    q_deck.filter.return_value.first.return_value = None

    mock_db.query.side_effect = [q_game, q_hand, q_draft, q_deck]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(Exception) as excinfo:
            await robar_draft_logic({"player_id": player_id, "game_id": game_id, "card_id": card_id}, mock_db)

    assert "404" in str(excinfo.value) or "fila de deck no encontrada" in str(excinfo.value).lower()
    mock_db.commit.assert_not_called()
    assert getattr(b, "await_args_list", []) == []


@pytest.mark.asyncio
async def test_robar_draft_no_regular_cards_to_replace_keeps_two_in_draft_and_broadcasts():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id = 91, 92

    # Draft inicial con 3 cartas (pos 1,2,3). Se robará pos 3
    d1, d2, d3 = [MagicMock(spec=Deck) for _ in range(3)]
    c1, c2, c3 = [MagicMock(spec=Card) for _ in range(3)]
    for pos, (d, c) in enumerate([(d1, c1), (d2, c2), (d3, c3)], start=1):
        d.game_id = game_id; d.card_id = 5000 + pos; d.position_draft = pos
        d.draft = True; d.taken = False; d.discarded = False; d.position_regular = None
        c.card_id = d.card_id; c.game_id = game_id; c.player_id = None; c.discarded = False
        c.card_type = "detective"; c.description = f"C{pos}"

    selected = c3; selected_deck = d3

    # Mano < 6
    q_hand = MagicMock(); q_hand.filter.return_value.all.return_value = []

    # Game en progreso y turno del jugador
    q_game = MagicMock()
    game = MagicMock(spec=Game)
    game.state = "in_progress"
    game.turn_player_id = player_id
    q_game.filter.return_value.first.return_value = game

    # draft_card (first)
    q_draft = MagicMock()
    (
        q_draft.join.return_value
        .filter.return_value
        .first
    ).return_value = selected

    # deck_row de seleccionada
    q_deck_row = MagicMock()
    q_deck_row.filter.return_value.first.return_value = selected_deck

    # next_regular no existe
    q_next = MagicMock()
    (
        q_next.filter.return_value
        .order_by.return_value
        .first
    ).return_value = None

    # draft_cards de respuesta: quedan solo 2 cartas en draft (pos 1 y 2)
    q_draft_resp = MagicMock()
    base_q2 = (
        q_draft_resp.join.return_value
        .filter.return_value
    )
    # Soporta ambas variantes: con y sin order_by()
    base_q2.all.return_value = [c1, c2]
    base_q2.order_by.return_value.all.return_value = [c1, c2]

    # updated hand
    q_updated = MagicMock()
    q_updated.filter.return_value.all.return_value = [selected]

    mock_db.query.side_effect = [q_game, q_hand, q_draft, q_deck_row, q_next, q_draft_resp, q_updated]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b, \
         patch("app.crud.GameService.remaining_cards", return_value=10):
        # Act
        res = await robar_draft_logic({"player_id": player_id, "game_id": game_id, "card_id": selected.card_id}, mock_db)

    # Assert: la carta seleccionada se asigna
    assert selected.player_id == player_id
    # Se saca del draft
    assert selected_deck.draft is False and selected_deck.position_draft is None and selected_deck.taken is True
    # Sin reemplazo, solo 2 cartas en draft
    assert isinstance(res["draft_cards"], list) and len(res["draft_cards"]) == 2
    assert [d["card_id"] for d in res["draft_cards"]] == [c1.card_id, c2.card_id]

    # Broadcasts enviados
    payloads = [c.args[0] for c in getattr(b, "await_args_list", [])]
    titles = [p.get("titulo") for p in payloads if isinstance(p, dict)]
    assert "jugador_repone" in titles and "robar_draft" in titles


@pytest.mark.asyncio
async def test_robar_draft_rejects_when_not_player_turn_broadcasts_error():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, card_id = 7, 8, 9000

    # Game existe pero NO es el turno del jugador
    q_game = MagicMock()
    game = MagicMock(spec=Game)
    game.state = "in_progress"
    game.turn_player_id = 999  # distinto del player
    q_game.filter.return_value.first.return_value = game

    mock_db.query.side_effect = [q_game]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(Exception) as excinfo:
            await robar_draft_logic({"player_id": player_id, "game_id": game_id, "card_id": card_id}, mock_db)

    # Debe ser 400 y emitir mensaje_error
    assert "400" in str(excinfo.value) or "no es tu turno" in str(excinfo.value).lower()
    assert getattr(mock_db, "commit").call_count == 0
    # Validar broadcast de error
    assert len(getattr(b, "await_args_list", [])) >= 1
    payload = b.await_args_list[0].args[0]
    assert payload["titulo"] == "mensaje_error"
    assert payload["datos"]["status_code"] == 400
    assert payload["datos"]["detail"] == "No es tu turno"