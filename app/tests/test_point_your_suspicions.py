import pytest
from unittest.mock import MagicMock, AsyncMock, patch
import app.crud as crud
from app.models import Game, Player, Secret, Card

@pytest.mark.asyncio
async def test_point_your_suspicions_starts_voting_and_broadcasts_to_all():
    mock_db = MagicMock()
    game_id = 1
    player_id = 10
    card_id = 250

    # Game y players
    mock_game = MagicMock(spec=Game); mock_game.game_id = game_id; mock_game.event_active = None
    players = [MagicMock(spec=Player, player_id=i, name=f"P{i}", game_id=game_id) for i in (10, 11, 12)]

    def q(model, *a, **k):
        q = MagicMock()
        if model is Game:
            q.filter.return_value.first.return_value = mock_game
        if model is Player:
            q.filter.return_value.all.return_value = players
        return q

    mock_db.query.side_effect = q

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast:
        res = await crud.play_point_your_suspicions(player_id, game_id, card_id, mock_db)

    assert res["event_name"] == "point_your_suspicions"
    # Debe haberse enviado un 'elegir_jugador_evento' por cada jugador
    titles = [call.args[0]["titulo"] for call in bcast.await_args_list]
    assert titles.count("elegir_jugador_evento") == len(players)

    # actor_player_id debe incluir a todos
    actor_ids = {call.args[0]["datos"]["actor_player_id"] for call in bcast.await_args_list if call.args[0]["titulo"]=="elegir_jugador_evento"}
    assert actor_ids == {10, 11, 12}

@pytest.mark.asyncio
async def test_point_your_suspicions_full_voting_flow_and_secret_selection():
    mock_db = MagicMock()
    game_id = 2
    initiator = 1
    card_id = 251

    # Game y players (3 jugadores)
    mock_game = MagicMock(spec=Game); mock_game.game_id = game_id; mock_game.event_active = None
    players = [MagicMock(spec=Player, player_id=i, name=f"P{i}", game_id=game_id) for i in (1, 2, 3)]
    # Secrets del ganador (P2) no revelados
    s1 = MagicMock(spec=Secret, secret_id=101, game_id=game_id, player_id=2, revealed=False, description="6")

    def q(model, *a, **k):
        q = MagicMock()
        if model is Game:
            q.filter.return_value.first.return_value = mock_game
        if model is Player:
            q.filter.return_value.all.return_value = players
            q.filter.return_value.count.return_value = len(players)
        if model is Secret:
            # Al terminar la votación, pedimos secretos de winner=2
            q.filter.return_value.all.return_value = [s1]
        return q

    mock_db.query.side_effect = q

    # 1) Iniciar evento
    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast:
        await crud.play_point_your_suspicions(initiator, game_id, card_id, mock_db)

    # Forzar estado event_active
    mock_game.event_active = "point_your_suspicions"

    # 2) Registrar votos: P1->P2, P2->P2, P3->P3 => gana P2
    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast2:
        res1 = await crud.choose_player_event_logic({"player_id": 1, "game_id": game_id, "target_player_id": 2}, mock_db)
        res2 = await crud.choose_player_event_logic({"player_id": 2, "game_id": game_id, "target_player_id": 2}, mock_db)
        res3 = await crud.choose_player_event_logic({"player_id": 3, "game_id": game_id, "target_player_id": 3}, mock_db)

    assert res3["event_executed"] == "pys_voting_finished"
    assert res3["winner_player_id"] == 2
    # Debe haber 'elegir_secreto_evento' dirigido al winner (actor_player_id = 2)
    titles = [c.args[0]["titulo"] for c in bcast2.await_args_list]
    assert "elegir_secreto_evento" in titles
    ev_calls = [c for c in bcast2.await_args_list if c.args[0]["titulo"] == "elegir_secreto_evento"]
    assert any(call.args[0]["datos"]["actor_player_id"] == 2 for call in ev_calls)

@pytest.mark.asyncio
async def test_point_your_suspicions_tie_breaks_by_initiator_choice():
    mock_db = MagicMock()
    game_id = 3
    initiator = 10
    card_id = 252

    mock_game = MagicMock(spec=Game); mock_game.game_id = game_id; mock_game.event_active = None
    # 4 jugadores
    players = [MagicMock(spec=Player, player_id=i, name=f"P{i}", game_id=game_id) for i in (10, 11, 12, 13)]
    # secretos para el ganador que desempata el iniciador
    winner_secret = MagicMock(spec=Secret, secret_id=301, game_id=game_id, player_id=12, revealed=False, description="6")

    calls = {"n": 0}
    def q(model, *a, **k):
        q = MagicMock()
        if model is Game:
            q.filter.return_value.first.return_value = mock_game
        if model is Player:
            q.filter.return_value.all.return_value = players
            q.filter.return_value.count.return_value = len(players)
        if model is Secret:
            # al terminar, winner esperado=12 por elección del iniciador
            q.filter.return_value.all.return_value = [winner_secret]
        return q

    mock_db.query.side_effect = q

    with patch("app.crud.manager.broadcast", new=AsyncMock()):
        await crud.play_point_your_suspicions(initiator, game_id, card_id, mock_db)

    mock_game.event_active = "point_your_suspicions"

    # Votos: 10->12 (iniciador), 11->13, 12->13, 13->12 => 12 y 13 empatan a 2, gana 12 por elección del iniciador
    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        await crud.choose_player_event_logic({"player_id": 10, "game_id": game_id, "target_player_id": 12}, mock_db)
        await crud.choose_player_event_logic({"player_id": 11, "game_id": game_id, "target_player_id": 13}, mock_db)
        await crud.choose_player_event_logic({"player_id": 12, "game_id": game_id, "target_player_id": 13}, mock_db)
        res = await crud.choose_player_event_logic({"player_id": 13, "game_id": game_id, "target_player_id": 12}, mock_db)

    assert res["event_executed"] == "pys_voting_finished"
    assert res["winner_player_id"] == 12
    # Se pidió elegir secreto al winner 12
    ev_calls = [c for c in b.await_args_list if c.args[0]["titulo"] == "elegir_secreto_evento"]
    assert any(call.args[0]["datos"]["actor_player_id"] == 12 for call in ev_calls)

@pytest.mark.asyncio
async def test_point_your_suspicions_reveal_secret_and_finish():
    mock_db = MagicMock()
    game_id = 4
    initiator = 20
    card_id = 253
    winner = 22
    secret_id = 777

    # Estado previo: event_active en etapa de elegir secreto
    mock_game = MagicMock(spec=Game); mock_game.game_id = game_id; mock_game.event_active = "point_your_suspicions_choose_secret"
    secret = MagicMock(spec=Secret, secret_id=secret_id, game_id=game_id, player_id=winner, revealed=False, description="6")

    def q(model, *a, **k):
        q = MagicMock()
        if model is Game:
            q.filter.return_value.first.return_value = mock_game
        if model is Secret:
            q.filter.return_value.first.return_value = secret
        if model.__name__ == "Card":
            # _discard_event_card puede consultar
            q.filter.return_value.first.return_value = MagicMock(spec=Card, card_id=card_id, game_id=game_id, discarded=False)
        return q

    mock_db.query.side_effect = q

    # Cargar estado de votación para conocer el event_card_id
    crud.POINT_VOTE_STATE[game_id] = {"initiator_id": initiator, "event_card_id": card_id, "votes": {}}

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await crud.robar_secreto_event_logic({"player_id": winner, "game_id": game_id, "secret_id": secret_id, "event_card_id": card_id}, mock_db)

    assert res["event_executed"] == "point_your_suspicions_reveal"
    # Debe revelarse el secreto
    assert secret.revealed is True
    # Y el estado debe limpiarse
    assert crud.POINT_VOTE_STATE.get(game_id) is None