import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.crud import abandon_game_logic
from app.models import Player, Game


@pytest.mark.asyncio
async def test_abandonar_partida_host_elimina_todo_y_desasigna_ws():
    # Arrange
    mock_db = MagicMock()

    player_id = 10
    game_id = 1

    # Player host
    player = MagicMock(spec=Player)
    player.player_id = player_id
    player.game_id = game_id

    # Game waiting con host=player_id
    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.state = "waiting"
    game.host_id = player_id

    # Query mocks
    q_player = MagicMock()
    q_player.filter.return_value.first.return_value = player

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_delete_players = MagicMock()
    q_delete_players.filter.return_value.delete.return_value = 2

    mock_db.query.side_effect = [
        q_player,         # get player
        q_game,           # get game
        q_delete_players  # delete players
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.crud.manager.set_game", new=MagicMock()) as set_game:
        # Simular conexiones: 2 en el room del game y 1 en otro
        import app.crud as crud_mod
        crud_mod.manager.connections = [
            (str(game_id), "ws1", None),
            (str(game_id), "ws2", None),
            ("other", "wsx", None),
        ]

        # Act
        res = await abandon_game_logic(player_id, "host_ws", mock_db)

    # Assert DB: host_id nulled, players borrados, game borrado, commits realizados
    assert game.host_id is None
    # Al menos 3 commits: null host, delete players, delete game
    assert mock_db.commit.call_count >= 3
    mock_db.delete.assert_called_once_with(game)

    # WS: broadcast room "partida_cancelada" y global "partida_eliminada"
    # Revisar llamadas y sus args (payload y room opcional)
    room_calls = [c for c in bcast.await_args_list if len(c.args) >= 2]
    global_calls = [c for c in bcast.await_args_list if len(c.args) == 1]

    assert any(c.args[0].get("titulo") == "partida_cancelada" and c.args[1] == str(game_id) for c in room_calls)
    assert any(c.args[0].get("titulo") == "partida_eliminada" for c in global_calls)

    # WS: desasigna todas las conexiones del room (ws1, ws2) pero no la de otro game
    called_with = [tuple(call.args) for call in set_game.call_args_list]
    assert ("ws1", None) in called_with
    assert ("ws2", None) in called_with
    assert ("wsx", None) not in called_with

    # Respuesta
    assert res["game_deleted"] is True
    assert res["game_id"] == game_id
    assert res["player_id"] == player_id


@pytest.mark.asyncio
async def test_abandonar_partida_jugador_normal_elimina_player_actualiza_contadores_y_desasigna_su_ws():
    # Arrange
    mock_db = MagicMock()

    player_id = 20
    game_id = 2
    ws_id = "wsA"

    # Player normal
    player = MagicMock(spec=Player)
    player.player_id = player_id
    player.game_id = game_id

    # Game waiting con host distinto
    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.state = "waiting"
    game.host_id = 99

    # Query mocks
    q_player = MagicMock()
    q_player.filter.return_value.first.return_value = player

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_count = MagicMock()
    q_count.filter.return_value.count.return_value = 3

    mock_db.query.side_effect = [
        q_player,  # get player
        q_game,    # get game
        q_count    # count remaining players
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.crud.manager.set_game", new=MagicMock()) as set_game:
        # Act
        res = await abandon_game_logic(player_id, ws_id, mock_db)

    # Assert DB: se borró el jugador y se commiteó
    mock_db.delete.assert_called_once_with(player)
    assert mock_db.commit.call_count >= 1

    # WS: room "jugador_abandona_lobby" y global "jugador_salio_lista"
    room_calls = [c for c in bcast.await_args_list if len(c.args) >= 2]
    global_calls = [c for c in bcast.await_args_list if len(c.args) == 1]

    assert any(
        c.args[0].get("titulo") == "jugador_abandona_lobby"
        and c.args[0]["datos"]["game_id"] == game_id
        and c.args[0]["datos"]["exit_player_id"] == player_id
        and c.args[0]["datos"]["player_count"] == 3
        and c.args[1] == str(game_id)
        for c in room_calls
    )
    assert any(
        c.args[0].get("titulo") == "jugador_salio_lista"
        and c.args[0]["datos"]["game_id"] == game_id
        and c.args[0]["datos"]["player_count"] == 3
        for c in global_calls
    )

    # WS: desasignar SOLO su ws_id
    set_game.assert_called_once_with(ws_id, None)

    # Respuesta
    assert res["game_deleted"] is False
    assert res["player_count"] == 3
    assert res["game_id"] == game_id
    assert res["player_id"] == player_id


@pytest.mark.asyncio
async def test_abandonar_partida_falla_si_partida_en_curso():
    # Arrange
    mock_db = MagicMock()

    player_id = 30
    game_id = 3

    player = MagicMock(spec=Player)
    player.player_id = player_id
    player.game_id = game_id

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.state = "in_progress"
    game.host_id = 30

    q_player = MagicMock()
    q_player.filter.return_value.first.return_value = player

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    mock_db.query.side_effect = [q_player, q_game]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.crud.manager.set_game", new=MagicMock()) as set_game:
        # Act / Assert
        with pytest.raises(Exception) as excinfo:
            await abandon_game_logic(player_id, "wsX", mock_db)

    # No borra nada ni hace broadcasts
    mock_db.delete.assert_not_called()
    assert getattr(bcast, "await_args_list", []) == []
    set_game.assert_not_called()
    assert "Solo se puede abandonar la partida antes de que inicie" in str(excinfo.value)


@pytest.mark.asyncio
async def test_abandonar_partida_404_jugador_no_encontrado():
    # Arrange
    mock_db = MagicMock()

    q_player = MagicMock()
    q_player.filter.return_value.first.return_value = None
    mock_db.query.side_effect = [q_player]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.crud.manager.set_game", new=MagicMock()) as set_game:
        with pytest.raises(Exception) as excinfo:
            await abandon_game_logic(999, "wsZ", mock_db)

    mock_db.delete.assert_not_called()
    set_game.assert_not_called()
    assert getattr(bcast, "await_args_list", []) == []
    assert "Jugador no encontrado" in str(excinfo.value)


@pytest.mark.asyncio
async def test_abandonar_partida_404_partida_no_encontrada():
    # Arrange
    mock_db = MagicMock()

    player = MagicMock(spec=Player)
    player.player_id = 40
    player.game_id = 404

    q_player = MagicMock()
    q_player.filter.return_value.first.return_value = player

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = None

    mock_db.query.side_effect = [q_player, q_game]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.crud.manager.set_game", new=MagicMock()) as set_game:
        with pytest.raises(Exception) as excinfo:
            await abandon_game_logic(40, "wsY", mock_db)

    mock_db.delete.assert_not_called()
    set_game.assert_not_called()
    assert getattr(bcast, "await_args_list", []) == []
    assert "Partida no encontrada" in str(excinfo.value)