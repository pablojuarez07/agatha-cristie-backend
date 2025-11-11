import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from types import SimpleNamespace
from app.models import Game, Player
from app.crud import _broadcast_social_disgrace, finish_by_social_disgrace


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
    el juego debe pasar a 'finished' y emitir 'victoria_desgracia_social'.
    (Actualizado: orden real de queries -> Game, PlayersAll, MurdererJoin, AccompliceJoin)
    """
    mock_db = MagicMock()
    game_id = 42
    game = SimpleNamespace(game_id=game_id, state="in_progress")

    murderer = SimpleNamespace(
        player_id=10, game_id=game_id,
        murderer=True, accomplice=False, social_disgrace=False,
        name="P10", avatar="a10.png"  # FIX: requerido por el payload real
    )
    accomplice = SimpleNamespace(
        player_id=11, game_id=game_id,
        murderer=False, accomplice=True, social_disgrace=False,
        name="P11", avatar="a11.png"  # FIX
    )
    innocent_a = SimpleNamespace(player_id=21, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    innocent_b = SimpleNamespace(player_id=22, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    all_players = [murderer, accomplice, innocent_a, innocent_b]

    # 1) Game
    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game
    # 2) Players all()
    q_players_all = MagicMock()
    q_players_all.filter.return_value.all.return_value = all_players
    # 3) Murderer join(...) first()
    q_player_murderer = MagicMock()
    q_player_murderer.join.return_value.filter.return_value.first.return_value = murderer
    # 4) Accomplice join(...) first()
    q_player_accomplice = MagicMock()
    q_player_accomplice.join.return_value.filter.return_value.first.return_value = accomplice

    mock_db.query.side_effect = [q_game, q_players_all, q_player_murderer, q_player_accomplice]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await finish_by_social_disgrace(mock_db, game_id)

    assert game.state == "finished"
    mock_broadcast.assert_awaited_once()
    payload, channel = mock_broadcast.await_args.args
    assert channel == str(game_id)
    assert payload["titulo"] == "victoria_desgracia_social"
    assert payload["datos"]["game_id"] == game_id
    asesino = payload["datos"].get("asesino")
    complice = payload["datos"].get("complice")
    assert asesino and asesino["player_id"] == murderer.player_id
    assert complice and complice["player_id"] == accomplice.player_id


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

    # Preparar mocks para las 4 llamadas a db.query: Game, Player(all), Player(join/3), Player(join/4)
    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_players_all = MagicMock()
    q_players_all.filter.return_value.all.return_value = all_players

    # murder/accomplice con .join(...).filter(...).first()
    q_player_murderer = MagicMock()
    q_player_murderer.join.return_value.filter.return_value.first.return_value = murderer

    q_player_accomplice = MagicMock()
    q_player_accomplice.join.return_value.filter.return_value.first.return_value = accomplice

    mock_db.query.side_effect = [q_game, q_players_all, q_player_murderer, q_player_accomplice]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await finish_by_social_disgrace(mock_db, game_id)

    # No debe terminar
    assert game.state == "in_progress"
    mock_broadcast.assert_not_awaited()


@pytest.mark.asyncio
async def test_finish_ignores_accomplice_disgrace_state():
    """
    Debe finalizar aunque el cómplice NO esté en desgracia si todos los inocentes sí lo están.
    Orden real de queries: Game, PlayersAll, MurdererJoin, AccompliceJoin.
    """
    mock_db = MagicMock()
    game_id = 99
    game = SimpleNamespace(game_id=game_id, state="in_progress")

    murderer = SimpleNamespace(
        player_id=100, game_id=game_id,
        murderer=True, accomplice=False, social_disgrace=False,
        name="P100", avatar="a100.png"  # FIX
    )
    accomplice = SimpleNamespace(
        player_id=200, game_id=game_id,
        murderer=False, accomplice=True, social_disgrace=False,
        name="P200", avatar="a200.png"  # FIX
    )
    innocent_a = SimpleNamespace(player_id=300, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    innocent_b = SimpleNamespace(player_id=400, game_id=game_id, murderer=False, accomplice=False, social_disgrace=True)
    all_players = [murderer, accomplice, innocent_a, innocent_b]

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game
    q_players_all = MagicMock()
    q_players_all.filter.return_value.all.return_value = all_players
    q_player_murderer = MagicMock()
    q_player_murderer.join.return_value.filter.return_value.first.return_value = murderer
    q_player_accomplice = MagicMock()
    q_player_accomplice.join.return_value.filter.return_value.first.return_value = accomplice

    mock_db.query.side_effect = [q_game, q_players_all, q_player_murderer, q_player_accomplice]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as mock_broadcast:
        await finish_by_social_disgrace(mock_db, game_id)

    assert game.state == "finished"
    mock_broadcast.assert_awaited_once()
    payload, channel = mock_broadcast.await_args.args
    assert payload["titulo"] == "victoria_desgracia_social"
    asesino = payload["datos"].get("asesino")
    complice = payload["datos"].get("complice")
    assert asesino and asesino["player_id"] == murderer.player_id
    assert complice and complice["player_id"] == accomplice.player_id