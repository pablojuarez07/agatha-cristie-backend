# Backend/tests/test_lobby.py
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))


import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch, create_autospec
from sqlalchemy.orm import Session
from main import app
from app.crud import get_lobby_logic
from app.models import Game, Player
from fastapi import HTTPException, status
from app.api.rest.endpoints import get_db

@pytest.fixture
def client():
    """Fixture para el cliente de prueba"""
    mock_db = MagicMock(spec=Session)
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

@pytest.fixture
def mock_db():
    """Fixture para la base de datos mock"""
    return MagicMock(spec=Session)

class TestLobbyEndpoint:
    """Tests para el endpoint /partida/{game_id}/lobby"""
    
    # ✅ TEST 1: Caso exitoso - lobby con jugadores
    def test_get_lobby_exitoso(self, client):
        # Datos mock de respuesta esperada
        mock_response = {
            "game_id": 1,
            "state": "waiting",
            "max_players": 6,
            "min_players": 4,
            "current_players": 3,
            "host_id": 1,
            "players": [
                {"player_id": 1, "name": "Ana", "avatar": "avatar1", "is_host": True},
                {"player_id": 2, "name": "Carlos", "avatar": "avatar2", "is_host": False},
                {"player_id": 3, "name": "Maria", "avatar": "avatar3", "is_host": False}
            ]
        }
        
        with patch("app.api.rest.endpoints.get_lobby_logic", return_value=mock_response) as mock_logic:
            response = client.get("/partida/1/lobby")
            
            # Verificaciones
            assert response.status_code == 200
            mock_logic.assert_called_once_with(1, client.app.dependency_overrides[get_db]())
            
            data = response.json()
            assert data["game_id"] == 1
            assert data["state"] == "waiting"
            assert data["max_players"] == 6
            assert data["min_players"] == 4
            assert data["current_players"] == 3
            assert data["host_id"] == 1
            assert len(data["players"]) == 3
            assert data["players"][0]["is_host"] == True

    # ✅ TEST 2: Partida no existe
    def test_get_lobby_partida_no_existe(self, client):
        with patch("app.api.rest.endpoints.get_lobby_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404, 
                detail="Partida no encontrada"
            )
            
            response = client.get("/partida/999/lobby")
            assert response.status_code == 404
            assert "Partida no encontrada" in response.text

    # ✅ TEST 3: Error interno del servidor
    def test_get_lobby_error_interno(self, client):
        with patch("app.api.rest.endpoints.get_lobby_logic") as mock_logic:
            mock_logic.side_effect = Exception("Error de base de datos")
            
            response = client.get("/partida/1/lobby")
            assert response.status_code == 500
            assert "Error interno" in response.text

    # ✅ TEST 4: Lobby vacío (sin jugadores)
    def test_get_lobby_vacio(self, client):
        mock_response = {
            "game_id": 2,
            "state": "waiting",
            "max_players": 6,
            "min_players": 4,
            "current_players": 0,
            "host_id": None,
            "players": []
        }
        
        with patch("app.api.rest.endpoints.get_lobby_logic", return_value=mock_response):
            response = client.get("/partida/2/lobby")
            
            assert response.status_code == 200
            data = response.json()
            assert data["current_players"] == 0
            assert data["players"] == []
            assert data["host_id"] is None

class TestLobbyLogicUnit:
    """Tests unitarios para la función get_lobby_logic"""
    
    # ✅ TEST 1: Lógica exitosa con jugadores
    def test_get_lobby_logic_exitosa(self, mock_db):
        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.max_players = 6
        mock_game.min_players = 4
        mock_game.host_id = 1
        
        # Mock de los jugadores
        mock_player1 = MagicMock()
        mock_player1.player_id = 1
        mock_player1.name = "Ana"
        mock_player1.avatar = "avatar1"
        
        mock_player2 = MagicMock()
        mock_player2.player_id = 2
        mock_player2.name = "Carlos"
        mock_player2.avatar = "avatar2"
        
        mock_player3 = MagicMock()
        mock_player3.player_id = 3
        mock_player3.name = "Maria"
        mock_player3.avatar = "avatar3"
        
        # Configurar los mocks
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_player1, mock_player2, mock_player3]
        
        # Ejecutar la función
        result = get_lobby_logic(1, mock_db)
        
        # Verificaciones
        assert result["game_id"] == 1
        assert result["state"] == "waiting"
        assert result["max_players"] == 6
        assert result["min_players"] == 4
        assert result["current_players"] == 3
        assert result["host_id"] == 1
        assert len(result["players"]) == 3
        
        # Verificar información de jugadores
        players = result["players"]
        assert players[0]["player_id"] == 1
        assert players[0]["name"] == "Ana"
        assert players[0]["avatar"] == "avatar1"
        assert players[0]["is_host"] == True  # Porque player_id == host_id
        
        assert players[1]["is_host"] == False
        assert players[2]["is_host"] == False

    # ✅ TEST 2: Partida no encontrada
    def test_get_lobby_logic_partida_no_existe(self, mock_db):
        # Configurar mock para que no encuentre la partida
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            get_lobby_logic(999, mock_db)
        
        assert exc_info.value.status_code == 404
        assert "Partida no encontrada" in exc_info.value.detail

    # ✅ TEST 3: Lobby sin host
    def test_get_lobby_logic_sin_host(self, mock_db):
        # Mock de partida sin host
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.max_players = 6
        mock_game.min_players = 4
        mock_game.host_id = None  # Sin host
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.name = "Jugador1"
        mock_player.avatar = "avatar1"
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_player]
        
        result = get_lobby_logic(1, mock_db)
        
        assert result["host_id"] is None
        assert result["players"][0]["is_host"] == False

    # ✅ TEST 4: Lobby vacío (sin jugadores)
    def test_get_lobby_logic_sin_jugadores(self, mock_db):
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.max_players = 6
        mock_game.min_players = 4
        mock_game.host_id = None
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = []  # Lista vacía
        
        result = get_lobby_logic(1, mock_db)
        
        assert result["current_players"] == 0
        assert result["players"] == []
        assert result["host_id"] is None

    # ✅ TEST 5: Error en la base de datos
    def test_get_lobby_logic_error_db(self, mock_db):
        # Simular error en la base de datos
        mock_db.query.side_effect = Exception("Error de conexión")
        
        with pytest.raises(HTTPException) as exc_info:
            get_lobby_logic(1, mock_db)
        
        assert exc_info.value.status_code == 500

class TestLobbyIntegration:
    """Tests de integración más completos"""
    
    def test_lobby_completo_flow(self, client):
        """Test completo del flujo: crear partida → agregar jugadores → obtener lobby"""
        
        # Primero crear una partida de prueba
        partida_data = {
            "game": {
                "max_players": 6,
                "min_players": 4
            },
            "player": {
                "name": "HostTest",
                "avatar": "host_avatar"
            }
        }
        
        # Mock para crear partida
        with patch("app.api.rest.endpoints.create_game_logic") as mock_create:
            mock_create.return_value = {
                "game_id": 100,
                "max_players": 6,
                "min_players": 4,
                "state": "waiting",
                "player_id": 1001,
                "player_name": "HostTest",
                "avatar": "host_avatar"
            }
            
            # Crear partida
            response_create = client.post("/crear_partida/test_ws_id", json=partida_data)
            assert response_create.status_code == 201
        
        # Mock para obtener lobby
        with patch("app.api.rest.endpoints.get_lobby_logic") as mock_lobby:
            mock_lobby.return_value = {
                "game_id": 100,
                "state": "waiting",
                "max_players": 6,
                "min_players": 4,
                "current_players": 1,
                "host_id": 1001,
                "players": [
                    {"player_id": 1001, "name": "HostTest", "avatar": "host_avatar", "is_host": True}
                ]
            }
            
            # Obtener lobby
            response_lobby = client.get("/partida/100/lobby")
            assert response_lobby.status_code == 200
            
            data = response_lobby.json()
            assert data["game_id"] == 100
            assert data["current_players"] == 1
            assert data["players"][0]["is_host"] == True

if __name__ == "__main__":
    pytest.main([__file__, "-v"])