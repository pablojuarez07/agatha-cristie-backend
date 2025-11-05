import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from app.models import Secret, Sets, Game, Player, Card, Deck


@pytest.mark.asyncio
async def test_broadcast_social_disgrace_payload():
    from app.crud import _broadcast_social_disgrace

    mock_db = MagicMock()
    game_id = 1

    # Cálculo determinista: player 1 => True, player 2 => False
    with patch("app.crud._compute_social_disgrace", side_effect=lambda db, gid, pid: pid == 1), \
         patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await _broadcast_social_disgrace(mock_db, game_id, [1, 2])

    # Se emite una sola vez con ambos estados
    mock_broadcast.assert_awaited_once()
    payload, channel = mock_broadcast.await_args.args
    assert channel == str(game_id)
    assert payload["titulo"] == "desgracia_social_actualizada"

    players = payload["datos"]["players_social_disgrace"]
    d = {p["player_id"]: p["desgracia_social"] for p in players}
    assert d[1] is True
    assert d[2] is False


@pytest.mark.asyncio
async def test_choose_secret_logic_reveal_triggers_disgrace_set_8():
    # Verifica que al revelar con set 7/8 se emite la actualización de desgracia social
    from app.crud import choose_secret_logic

    mock_db = MagicMock()
    set_id = 8
    player_id = 5
    game_id = 3
    secret_id = 77

    # Set de detective tipo "8" (Miss Marple) que revela
    mock_set = MagicMock(spec=Sets)
    mock_set.set_id = set_id
    mock_set.game_id = game_id
    mock_set.player_id = player_id
    mock_set.status = "complete"
    mock_set.detective_type = "8"

    # Secreto objetivo (no revelado, revelable)
    mock_secret = MagicMock(spec=Secret)
    mock_secret.secret_id = secret_id
    mock_secret.game_id = game_id
    mock_secret.player_id = player_id
    mock_secret.revealed = False
    mock_secret.description = "6"

    mock_game = MagicMock(spec=Game)
    mock_game.game_id = game_id

    def query_side_effect(model, *args, **kwargs):
        q = MagicMock()
        if getattr(model, "__name__", "") == "Sets":
            q.filter.return_value.first.return_value = mock_set
            return q
        if model is Secret:
            q.filter.return_value.first.return_value = mock_secret
            return q
        if model is Game:
            q.filter.return_value.first.return_value = mock_game
            return q
        return q

    mock_db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()):
        with patch("app.crud._broadcast_social_disgrace", new=AsyncMock()) as mock_disgrace:
            res = await choose_secret_logic({
                "set_id": set_id,
                "player_id": player_id,
                "game_id": game_id,
                "secret_id": secret_id
            }, mock_db)

    assert res["event_executed"] == "target_choose_and_reveal_secret"
    mock_disgrace.assert_awaited_once_with(mock_db, game_id, [player_id])


@pytest.mark.asyncio
async def test_apply_and_then_triggers_disgrace_for_both():
    # Verifica que el apply del evento emite actualización para dueño original y objetivo
    from app.crud import _apply_and_then_there_was_one_more

    mock_db = MagicMock()
    actor_id = 1
    game_id = 1
    secret_id = 456
    target_player_id = 2
    event_card_id = 123

    # Jugadores especiales para evitar ramas problemáticas
    mock_murderer = MagicMock(spec=Player)
    mock_murderer.player_id = 999
    mock_accomplice = None

    # Secreto a mover (no es "asesino"/"cómplice")
    mock_secret = MagicMock(spec=Secret)
    mock_secret.secret_id = secret_id
    mock_secret.game_id = game_id
    mock_secret.player_id = 9  # dueño original
    mock_secret.revealed = True
    mock_secret.description = "6"

    # Carta de evento
    mock_event_card = MagicMock(spec=Card)
    mock_event_card.card_id = event_card_id
    mock_event_card.game_id = game_id
    mock_event_card.discarded = False
    mock_event_card.player_id = actor_id
    mock_event_card.card_type = "event"
    mock_event_card.description = "22"

    # Deck
    mock_max_pos = (5,)
    mock_deck_row = MagicMock(spec=Deck)

    # Game
    mock_game = MagicMock(spec=Game)
    mock_game.game_id = game_id
    mock_game.event_active = "and_then_there_was_one_more"

    def query_side_effect(model, *args, **kwargs):
        q = MagicMock()
        if model is Player:
            # murderer, accomplice
            q.filter.return_value.first.side_effect = [mock_murderer, mock_accomplice]
            return q
        if model is Secret:
            # 1) obtener secreto por id -> first()
            q.filter.return_value.first.return_value = mock_secret
            # 2) desgracia social (listas) -> all()
            q.filter.return_value.all.return_value = [mock_secret]
            return q
        if model is Card:
            # event_card -> first()
            q.filter.return_value.first.return_value = mock_event_card
            # descartes -> all()
            q.join.return_value.filter.return_value.order_by.return_value.all.return_value = []
            # mano actor -> all()
            q.filter.return_value.all.return_value = []
            return q
        if model is Deck:
            # max position_discard y fila deck de la event card
            q.filter.return_value.order_by.return_value.first.return_value = mock_max_pos
            q.filter.return_value.first.return_value = mock_deck_row
            return q
        if model is Game:
            q.filter.return_value.first.return_value = mock_game
            return q
        return q

    mock_db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()):
        with patch("app.crud._broadcast_social_disgrace", new=AsyncMock()) as mock_disgrace:
            res = await _apply_and_then_there_was_one_more(
                actor_id, game_id, secret_id, target_player_id, event_card_id, mock_db
            )

    assert res["event_executed"] == "and_then_there_was_one_more"
    # Debe actualizar para dueño original (9) y target (2)
    mock_disgrace.assert_awaited_once()
    db_arg, gid, player_ids = mock_disgrace.await_args.args
    assert gid == game_id
    assert set(player_ids) == {9, target_player_id}


@pytest.mark.asyncio
async def test_compute_social_disgrace_true_if_complice_revealed():
    from app.crud import _compute_social_disgrace

    mock_db = MagicMock()
    game_id = 1
    player_id = 10

    complice = MagicMock(spec=Secret)
    complice.description = "4"; complice.revealed = True; complice.player_id = player_id
    other = MagicMock(spec=Secret)
    other.description = "6"; other.revealed = False; other.player_id = player_id

    # db.query(Secret).filter(...).all() -> [complice, other]
    q = MagicMock(); q.filter.return_value.all.return_value = [complice, other]
    mock_db.query.side_effect = lambda model, *a, **k: q if model is Secret else MagicMock()

    assert _compute_social_disgrace(mock_db, game_id, player_id) is True


@pytest.mark.asyncio
async def test_compute_social_disgrace_false_if_complice_hidden_and_not_all_revealed():
    from app.crud import _compute_social_disgrace

    mock_db = MagicMock()
    game_id = 1
    player_id = 10

    complice = MagicMock(spec=Secret)
    complice.description = "4"; complice.revealed = False; complice.player_id = player_id
    other = MagicMock(spec=Secret)
    other.description = "6"; other.revealed = False; other.player_id = player_id

    q = MagicMock(); q.filter.return_value.all.return_value = [complice, other]
    mock_db.query.side_effect = lambda model, *a, **k: q if model is Secret else MagicMock()

    assert _compute_social_disgrace(mock_db, game_id, player_id) is False


@pytest.mark.asyncio
async def test_broadcast_sets_player_social_disgrace_when_complice_revealed():
    from app.crud import _broadcast_social_disgrace

    mock_db = MagicMock()
    game_id = 2
    player_id = 20

    # Secrets: complice revelado
    complice = MagicMock(spec=Secret); complice.description = "4"; complice.revealed = True; complice.player_id = player_id
    q_secret = MagicMock(); q_secret.filter.return_value.all.return_value = [complice]

    # Player a persistir
    player = MagicMock(spec=Player); player.player_id = player_id; player.social_disgrace = False
    q_player = MagicMock(); q_player.filter.return_value.first.return_value = player

    def query_side_effect(model, *a, **k):
        if model is Secret: return q_secret
        if model is Player: return q_player
        return MagicMock()

    mock_db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_bcast:
        await _broadcast_social_disgrace(mock_db, game_id, [player_id])

    # Persistió True y lo emitió
    assert player.social_disgrace is True
    payload, channel = mock_bcast.await_args.args
    assert channel == str(game_id)
    assert payload["titulo"] == "desgracia_social_actualizada"
    datos = payload["datos"]; players = datos.get("players_social_disgrace") or datos.get("players")
    d = {p["player_id"]: p["desgracia_social"] for p in players}
    assert d[player_id] is True