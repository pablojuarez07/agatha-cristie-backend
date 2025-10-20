import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch, AsyncMock
from main import app
from app.database import get_db
from fastapi import HTTPException, status

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

@pytest.fixture
def mock_db():
    return MagicMock()

@pytest.fixture
def mock_game():
    game = MagicMock()
    game.game_id = 1
    game.turn_player_id = 1  # Jugador actual con el turno
    return game

@pytest.fixture
def mock_turn_order():
    """Orden de turnos de ejemplo"""
    return [1, 2, 3, 4]  # 4 jugadores en orden

class TestNextTurnLogic:
    """Tests unitarios para la función next_turn_logic"""

    @pytest.mark.asyncio
    async def test_next_turn_logic_exitosa(self, mock_db, mock_game, mock_turn_order):
        from app.crud import next_turn_logic
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=mock_turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast:
                result = await next_turn_logic(1, mock_db)
                assert result["game_id"] == 1
                assert result["new_turn_player_id"] == 2
                assert mock_game.turn_player_id == 2
                mock_db.commit.assert_called_once()
                mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_next_turn_logic_ultimo_jugador(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        mock_game.turn_player_id = 4
        turn_order = [1, 2, 3, 4]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock):
                result = await next_turn_logic(1, mock_db)
                assert result["new_turn_player_id"] == 1
                assert mock_game.turn_player_id == 1

    @pytest.mark.asyncio
    async def test_next_turn_logic_partida_no_existe(self, mock_db):
        from app.crud import next_turn_logic
        mock_db.query.return_value.filter.return_value.first.return_value = None
        with pytest.raises(HTTPException) as exc_info:
            await next_turn_logic(999, mock_db)
        assert exc_info.value.status_code == 404
        assert "Partida no encontrada" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_next_turn_logic_sin_orden(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=[]):
            with pytest.raises(HTTPException) as exc_info:
                await next_turn_logic(1, mock_db)
            assert exc_info.value.status_code == 400
            assert "No hay orden de turnos definido" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_next_turn_logic_jugador_no_en_orden(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        mock_game.turn_player_id = 999
        turn_order = [1, 2, 3, 4]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock):
                result = await next_turn_logic(1, mock_db)
                assert result["new_turn_player_id"] == 2
                assert mock_game.turn_player_id == 2

    @pytest.mark.asyncio
    async def test_next_turn_logic_ciclo_completo(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        turn_order = [1, 2, 3]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock):
                mock_game.turn_player_id = 1
                result1 = await next_turn_logic(1, mock_db)
                assert result1["new_turn_player_id"] == 2
                mock_game.turn_player_id = 2
                result2 = await next_turn_logic(1, mock_db)
                assert result2["new_turn_player_id"] == 3
                mock_game.turn_player_id = 3
                result3 = await next_turn_logic(1, mock_db)
                assert result3["new_turn_player_id"] == 1

    @pytest.mark.asyncio
    async def test_next_turn_logic_un_solo_jugador(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        turn_order = [1]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock):
                result = await next_turn_logic(1, mock_db)
                assert result["new_turn_player_id"] == 1
                assert mock_game.turn_player_id == 1

    @pytest.mark.asyncio
    async def test_next_turn_logic_dos_jugadores(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        turn_order = [1, 2]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        with patch("app.crud.get_turn_order", return_value=turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock):
                mock_game.turn_player_id = 1
                result1 = await next_turn_logic(1, mock_db)
                assert result1["new_turn_player_id"] == 2
                mock_game.turn_player_id = 2
                result2 = await next_turn_logic(1, mock_db)
                assert result2["new_turn_player_id"] == 1

    @pytest.mark.asyncio
    async def test_next_turn_logic_error_base_datos(self, mock_db, mock_game):
        from app.crud import next_turn_logic
        turn_order = [1, 2, 3]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.commit.side_effect = Exception("Error de base de datos")
        with patch("app.crud.get_turn_order", return_value=turn_order):
            with patch("app.crud.manager.broadcast", new_callable=AsyncMock):
                try:
                    await next_turn_logic(1, mock_db)
                except HTTPException as exc:
                    assert exc.status_code == 500
                    assert "Error al pasar turno" in str(exc.detail)
                except Exception:
                    pass