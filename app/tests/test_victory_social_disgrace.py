import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from types import SimpleNamespace
from app.models import Game, Player
from app.crud import _broadcast_social_disgrace, _maybe_finish_by_social_disgrace


@pytest.mark.asyncio
async def test_broadcast_social_disgrace_payload():
    mock_db = MagicMock()
    game_id = 1

    # Cálculo determinista: player 1 => True, player 2 => False
    with patch("app.crud._compute_social_disgrace", side_effect=lambda db, gid, pid: pid == 1), \
         patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await _broadcast_social_disgrace(mock_db, game_id, [1, 2])

    # Se emite con los estados esperados
    mock_broadcast.assert_awaited_once()
    payload, channel = mock_broadcast.await_args.args
    assert channel == str(game_id)
    assert payload["titulo"] == "desgracia_social_actualizada"

    datos = payload["datos"]
    players = datos.get("players_social_disgrace") or datos.get("players")
    assert isinstance(players, list)
    d = {p["player_id"]: p["desgracia_social"] for p in players}
    assert d[1] is True
    assert d[2] is False


@pytest.mark.asyncio
async def test_finish_game_when_all_innocents_disgraced():
    """
    Si todos los inocentes (no asesino ni cómplice) están en desgracia social,
    el juego debe pasar a 'finished' y emitir 'partida_termino' con reason='desgracia_social'.
    """
    mock_db = MagicMock()
    game_id = 42

    # Game en progreso
    game = SimpleNamespace(game_id=game_id, state="in_progress")

    # Jugadores: 1 asesino, 1 cómplice, 2 inocentes (ambos en desgracia)
    murderer = SimpleNamespace(player_id=10, game_id=game_id, murderer=True, accomplice=False, social_disgrace=False)
    accomplice = SimpleNamespace(player_id=11, game_id=game_id, murderer=False, accomplice=True, social_disgrace=False)
    innocent_a = SimpleNamespace(player_id=21, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    innocent_b = SimpleNamespace(player_id=22, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    all_players = [murderer, accomplice, innocent_a, innocent_b]

    # Query side effects ordenados para Player:
    # 1) murderer.first() -> murderer
    # 2) accomplice.first() -> accomplice
    # 3) players.all() -> all_players
    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_murderer = MagicMock()
    q_murderer.filter.return_value.first.return_value = murderer

    q_accomplice = MagicMock()
    q_accomplice.filter.return_value.first.return_value = accomplice

    q_players = MagicMock()
    q_players.filter.return_value.all.return_value = all_players

    player_query_calls = {"n": 0}

    def query_side_effect(model, *args, **kwargs):
        if model is Game:
            return q_game
        if model is Player:
            player_query_calls["n"] += 1
            if player_query_calls["n"] == 1:
                return q_murderer
            elif player_query_calls["n"] == 2:
                return q_accomplice
            else:
                return q_players
        return MagicMock()

    mock_db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await _maybe_finish_by_social_disgrace(mock_db, game_id)

    # Debe terminar la partida
    assert game.state == "finished"
    # Debe emitir 'partida_termino' con razón 'desgracia_social'
    assert mock_broadcast.await_count == 1
    payload, channel = mock_broadcast.await_args.args
    assert channel == str(game_id)
    assert payload["titulo"] == "partida_termino"
    assert payload["datos"]["game_id"] == game_id
    assert payload["datos"]["state"] == "finished"
    assert payload["datos"]["reason"] == "desgracia_social"
    assert payload["datos"]["winner_murderer"] == murderer.player_id
    assert payload["datos"]["winner_accomplice"] == accomplice.player_id


@pytest.mark.asyncio
async def test_not_finish_game_if_any_innocent_not_disgraced():
    """
    Si algún inocente NO está en desgracia social, no debe terminar la partida.
    """
    mock_db = MagicMock()
    game_id = 77

    game = SimpleNamespace(game_id=game_id, state="in_progress")

    murderer = SimpleNamespace(player_id=1, game_id=game_id, murderer=True, accomplice=False, social_disgrace=False)
    accomplice = SimpleNamespace(player_id=2, game_id=game_id, murderer=False, accomplice=True, social_disgrace=True)
    innocent_a = SimpleNamespace(player_id=3, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    innocent_b = SimpleNamespace(player_id=4, game_id=game_id, murderer=False, accomplice=False, social_disgrace=False)  # <- no está en desgracia
    all_players = [murderer, accomplice, innocent_a, innocent_b]

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_murderer = MagicMock()
    q_murderer.filter.return_value.first.return_value = murderer

    q_accomplice = MagicMock()
    q_accomplice.filter.return_value.first.return_value = accomplice

    q_players = MagicMock()
    q_players.filter.return_value.all.return_value = all_players

    calls = {"n": 0}
    def query_side_effect(model, *args, **kwargs):
        if model is Game:
            return q_game
        if model is Player:
            calls["n"] += 1
            if calls["n"] == 1:
                return q_murderer
            elif calls["n"] == 2:
                return q_accomplice
            else:
                return q_players
        return MagicMock()

    mock_db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await _maybe_finish_by_social_disgrace(mock_db, game_id)

    # No debe terminar
    assert game.state == "in_progress"
    mock_broadcast.assert_not_awaited()


@pytest.mark.asyncio
async def test_finish_ignores_accomplice_disgrace_state():
    """
    El estado de desgracia social del cómplice NO influye.
    Debe terminar aunque el cómplice no esté en desgracia si todos los inocentes sí lo están.
    """
    mock_db = MagicMock()
    game_id = 99

    game = SimpleNamespace(game_id=game_id, state="in_progress")

    murderer = SimpleNamespace(player_id=100, game_id=game_id, murderer=True, accomplice=False, social_disgrace=False)
    accomplice = SimpleNamespace(player_id=200, game_id=game_id, murderer=False, accomplice=True, social_disgrace=False)  # accomplice sin desgracia
    innocent_a = SimpleNamespace(player_id=300, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    innocent_b = SimpleNamespace(player_id=400, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    all_players = [murderer, accomplice, innocent_a, innocent_b]

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_murderer = MagicMock()
    q_murderer.filter.return_value.first.return_value = murderer

    q_accomplice = MagicMock()
    q_accomplice.filter.return_value.first.return_value = accomplice

    q_players = MagicMock()
    q_players.filter.return_value.all.return_value = all_players

    calls = {"n": 0}
    def query_side_effect(model, *args, **kwargs):
        if model is Game:
            return q_game
        if model is Player:
            calls["n"] += 1
            if calls["n"] == 1:
                return q_murderer
            elif calls["n"] == 2:
                return q_accomplice
            else:
                return q_players
        return MagicMock()

    mock_db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await _maybe_finish_by_social_disgrace(mock_db, game_id)

    # Debe finalizar aunque el cómplice no esté en desgracia
    assert game.state == "finished"
    payload, channel = mock_broadcast.await_args.args
    assert payload["titulo"] == "partida_termino"
    assert payload["datos"]["reason"] == "desgracia_social"
    assert payload["datos"]["winner_murderer"] == murderer.player_id
    assert payload["datos"]["winner_accomplice"] == accomplice.player_id