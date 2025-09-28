# tests/test_partida_iniciada.py
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from main import app
from app.models import Game, Player, Card
from fastapi import HTTPException, status
from app.api.rest.endpoints import get_db

@pytest.fixture
def client():
    """Fixture para el cliente de prueba"""
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

@pytest.fixture
def mock_db():
    """Fixture para la base de datos mock"""
    return MagicMock()

class TestPartidaIniciadaEndpoint:
    """Tests para el endpoint /partida/{game_id}/iniciada"""
    
    def test_get_partida_iniciada_exitosa(self, client):
        """Test caso exitoso - partida iniciada con jugadores y cartas"""
        mock_response = {
            "game_id": 1,
            "state": "in_progress",
            "current_turn_player_id": 2,
            "host_id": 1,
            "murderer_player_id": 3,
            "accomplice_player_id": 4,
            "total_players": 4,
            "remaining_cards": 15,
            "players": [
                {
                    "player_id": 1,
                    "name": "Ana",
                    "avatar": "avatar1",
                    "birthday": "1990-01-01",
                    "murderer": False,
                    "accomplice": False,
                    "is_host": True,
                    "hand_count": 3,
                    "hand_cards": [
                        {
                            "card_id": 101,
                            "game_id": 1,
                            "player_id": 1,
                            "card_type": "detective",
                            "description": "Detective #1",
                            "discarded": False
                        }
                    ]
                }
            ]
        }
        
        with patch("app.api.rest.endpoints.get_game_started_logic", return_value=mock_response):
            response = client.get("/partida/1/iniciada")
            
            assert response.status_code == 200
            data = response.json()
            assert data["game_id"] == 1
            assert data["state"] == "in_progress"

    def test_get_partida_iniciada_no_existe(self, client):
        """Test cuando la partida no existe"""
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404, 
                detail="Partida no encontrada"
            )
            
            response = client.get("/partida/999/iniciada")
            assert response.status_code == 404
            assert "Partida no encontrada" in response.text

    def test_get_partida_no_iniciada(self, client):
        """Test cuando la partida no está iniciada"""
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400, 
                detail="La partida no está en curso"
            )
            
            response = client.get("/partida/1/iniciada")
            assert response.status_code == 400
            assert "no está en curso" in response.text

    def test_get_partida_iniciada_error_interno(self, client):
        """Test cuando hay error interno del servidor"""
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_logic:
            mock_logic.side_effect = Exception("Error de base de datos")
            
            response = client.get("/partida/1/iniciada")
            assert response.status_code == 500
            assert "Error interno" in response.text

    """def test_get_partida_sin_complice(self, client):
        Test partida sin cómplice (menos de 5 jugadores)
        mock_response = {
            "game_id": 2,
            "state": "in_progress",
            "current_turn_player_id": 1,
            "host_id": 1,
            "murderer_player_id": 2,
            "accomplice_player_id": None,
            "total_players": 3,
            "remaining_cards": 20,
            "players": []
        }
        
        with patch("app.api.rest.endpoints.get_game_started_logic", return_value=mock_response):
            response = client.get("/partida/2/iniciada")
            assert response.status_code == 200
            data = response.json()
            assert data["accomplice_player_id"] is None
    """

    def test_get_partida_iniciada_jugador_sin_cartas(self, client):
        """Test cuando un jugador no tiene cartas"""
        mock_response = {
            "game_id": 2,
            "state": "in_progress",
            "current_turn_player_id": 1,
            "host_id": 1,
            "murderer_player_id": 2,
            "accomplice_player_id": None,
            "total_players": 2,
            "remaining_cards": 10,
            "players": [
                {
                    "player_id": 1,
                    "name": "Jugador1",
                    "avatar": "avatar1",
                    "murderer": False,
                    "accomplice": False,
                    "is_host": True,
                    "hand_count": 0,
                    "hand_cards": []
                }
            ]
        }
        
        with patch("app.api.rest.endpoints.get_game_started_logic", return_value=mock_response):
            response = client.get("/partida/2/iniciada")
            assert response.status_code == 200
            data = response.json()
            player = data["players"][0]
            assert player["hand_count"] == 0
            assert player["hand_cards"] == []

class TestPartidaIniciadaLogicUnit:
    """Tests unitarios para la función get_game_started_logic"""
    
    def test_get_partida_iniciada_logic_exitosa(self, mock_db):
        """Test lógica exitosa con jugadores y cartas"""
        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = 2
        mock_game.host_id = 1
        
        # Mock de los jugadores
        mock_player1 = MagicMock()
        mock_player1.player_id = 1
        mock_player1.name = "Ana"
        mock_player1.avatar = "avatar1"
        mock_player1.birthday = "1990-01-01"
        mock_player1.murderer = False
        mock_player1.accomplice = False
        
        mock_player2 = MagicMock()
        mock_player2.player_id = 2
        mock_player2.name = "Carlos"
        mock_player2.avatar = "avatar2"
        mock_player2.birthday = "1992-05-15"
        mock_player2.murderer = False
        mock_player2.accomplice = False
        
        mock_player3 = MagicMock()
        mock_player3.player_id = 3
        mock_player3.name = "Maria"
        mock_player3.avatar = "avatar3"
        mock_player3.birthday = "1988-11-20"
        mock_player3.murderer = True
        mock_player3.accomplice = False
        
        # Mock de las cartas
        mock_card1 = MagicMock(spec=Card)
        mock_card1.card_id = 101
        mock_card1.game_id = 1
        mock_card1.player_id = 1
        mock_card1.card_type = "detective"
        mock_card1.description = "Detective #1"
        mock_card1.discarded = False
        
        mock_card2 = MagicMock(spec=Card)
        mock_card2.card_id = 102
        mock_card2.game_id = 1
        mock_card2.player_id = 1
        mock_card2.card_type = "event"
        mock_card2.description = "Evento #1"
        mock_card2.discarded = False
        
        # Mock de los servicios
        mock_game_service = MagicMock()
        mock_game_service.remaining_cards.return_value = 15
        
        # Configurar los mocks
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            [mock_player1, mock_player2, mock_player3],  # Jugadores
            [mock_card1, mock_card2]                     # Cartas
        ]
        
        with patch('app.crud.GameService', return_value=mock_game_service):
            from app.crud import get_game_started_logic
            
            result = get_game_started_logic(1, mock_db)
            
            assert result["game_id"] == 1
            assert result["state"] == "in_progress"
            assert result["current_turn_player_id"] == 2
            assert result["host_id"] == 1
            assert result["murderer_player_id"] == 3
            assert result["accomplice_player_id"] is None
            assert result["total_players"] == 3
            assert result["remaining_cards"] == 15
            
            players = result["players"]
            assert len(players) == 3
            
            # Verificar jugador 1 tiene 2 cartas
            ana = next(p for p in players if p["player_id"] == 1)
            assert ana["hand_count"] == 2
            assert len(ana["hand_cards"]) == 2

    def test_get_partida_iniciada_logic_partida_no_existe(self, mock_db):
        """Test cuando la partida no existe"""
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        from app.crud import get_game_started_logic
        
        with pytest.raises(HTTPException) as exc_info:
            get_game_started_logic(999, mock_db)
        
        assert exc_info.value.status_code == 404
        assert "Partida no encontrada" in exc_info.value.detail

    def test_get_partida_iniciada_logic_no_iniciada(self, mock_db):
        """Test cuando la partida no está en progreso"""
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        
        from app.crud import get_game_started_logic
        
        with pytest.raises(HTTPException) as exc_info:
            get_game_started_logic(1, mock_db)
        
        assert exc_info.value.status_code == 400
        assert "no está en curso" in exc_info.value.detail

    def test_get_partida_iniciada_logic_error_servidor(self, mock_db):
        """Test cuando hay error en el servidor"""
        mock_db.query.side_effect = Exception("Error de conexión a BD")
        
        from app.crud import get_game_started_logic
        
        with pytest.raises(HTTPException) as exc_info:
            get_game_started_logic(1, mock_db)
        
        assert exc_info.value.status_code == 500
        assert "Error al obtener información" in exc_info.value.detail

    def test_get_partida_iniciada_logic_sin_cartas(self, mock_db):
        """Test cuando no hay cartas en la partida"""
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = 1
        mock_game.host_id = 1
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.name = "Jugador1"
        mock_player.avatar = "avatar1"
        mock_player.murderer = False
        mock_player.accomplice = False
        
        mock_game_service = MagicMock()
        mock_game_service.remaining_cards.return_value = 0
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            [mock_player],  # Jugadores
            []              # Cartas vacías
        ]
        
        with patch('app.crud.GameService', return_value=mock_game_service):
            from app.crud import get_game_started_logic
            
            result = get_game_started_logic(1, mock_db)
            
            player = result["players"][0]
            assert player["hand_count"] == 0
            assert player["hand_cards"] == []

    """def test_get_partida_iniciada_logic_con_cartas_agrupadas(self, mock_db):
        Test específico para verificar agrupación correcta de cartas por jugador
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = 1
        mock_game.host_id = 1
        
        mock_player1 = MagicMock()
        mock_player1.player_id = 1
        mock_player1.name = "Jugador1"
        mock_player1.avatar = "avatar1"
        mock_player1.murderer = False
        mock_player1.accomplice = False
        
        mock_player2 = MagicMock()
        mock_player2.player_id = 2
        mock_player2.name = "Jugador2"
        mock_player2.avatar = "avatar2"
        mock_player2.murderer = False
        mock_player2.accomplice = False
        
        # Cartas para diferentes jugadores
        mock_cards = []
        for i in range(3):
            card = MagicMock(spec=Card)
            card.card_id = 100 + i
            card.game_id = 1
            card.player_id = 1 if i < 2 else 2  # 2 cartas para jugador1, 1 para jugador2
            card.card_type = f"type_{i}"
            card.description = f"Carta {i}"
            card.discarded = False
            mock_cards.append(card)
        
        mock_game_service = MagicMock()
        mock_game_service.remaining_cards.return_value = 10
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            [mock_player1, mock_player2],  # Jugadores
            mock_cards                      # Cartas
        ]
        
        with patch('app.crud.GameService', return_value=mock_game_service):
            from app.crud import get_game_started_logic
            
            result = get_game_started_logic(1, mock_db)
            
            players = result["players"]
            jugador1 = next(p for p in players if p["player_id"] == 1)
            jugador2 = next(p for p in players if p["player_id"] == 2)
            
            assert jugador1["hand_count"] == 2
            assert jugador2["hand_count"] == 1
            assert len(jugador1["hand_cards"]) == 2
            assert len(jugador2["hand_cards"]) == 1
    """
class TestPartidaIniciadaIntegration:
    """Tests de integración más completos"""
    
    def test_flujo_completo_partida_iniciada(self, client):
        """Test completo del flujo: crear partida → iniciar partida → obtener info partida iniciada"""
        
        with patch("app.api.rest.endpoints.create_game_logic") as mock_create:
            mock_create.return_value = {
                "game_id": 100,
                "max_players": 6,
                "min_players": 4,
                "state": "waiting",
                "player_id": 1001,
                "player_name": "HostTest"
            }
            
            partida_data = {
                "game": {"max_players": 6, "min_players": 4},
                "player": {"name": "HostTest", "avatar": "host_avatar"}
            }
            response_create = client.post("/crear_partida/test_ws_id", json=partida_data)
            assert response_create.status_code == 201
        
        with patch("app.api.rest.endpoints.init_game_logic") as mock_init:
            mock_init.return_value = {
                "game_id": 100,
                "state": "in_progress",
                "turn_player_id": 1001,
                "murderer": 1002,
                "accomplice": 1003
            }
            
            response_init = client.put("/iniciar_partida/100")
            assert response_init.status_code == 200
        
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_started:
            mock_started.return_value = {
                "game_id": 100,
                "state": "in_progress",
                "current_turn_player_id": 1001,
                "host_id": 1001,
                "murderer_player_id": 1002,
                "accomplice_player_id": 1003,
                "total_players": 4,
                "remaining_cards": 18,
                "players": [
                    {
                        "player_id": 1001,
                        "name": "HostTest",
                        "avatar": "host_avatar",
                        "murderer": False,
                        "accomplice": False,
                        "is_host": True,
                        "hand_count": 6,
                        "hand_cards": []
                    }
                ]
            }
            
            response_started = client.get("/partida/100/iniciada")
            assert response_started.status_code == 200
            data = response_started.json()
            assert data["state"] == "in_progress"

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
# tests/test_partida_iniciada.py
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from main import app
from app.models import Game, Player, Card
from fastapi import HTTPException, status
from app.api.rest.endpoints import get_db

@pytest.fixture
def client():
    """Fixture para el cliente de prueba"""
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

@pytest.fixture
def mock_db():
    """Fixture para la base de datos mock"""
    return MagicMock()

class TestPartidaIniciadaEndpoint:
    """Tests para el endpoint /partida/{game_id}/iniciada"""
    
    def test_get_partida_iniciada_exitosa(self, client):
        """Test caso exitoso - partida iniciada con jugadores y cartas"""
        mock_response = {
            "game_id": 1,
            "state": "in_progress",
            "current_turn_player_id": 2,
            "host_id": 1,
            "murderer_player_id": 3,
            "accomplice_player_id": 4,
            "total_players": 4,
            "remaining_cards": 15,
            "players": [
                {
                    "player_id": 1,
                    "name": "Ana",
                    "avatar": "avatar1",
                    "birthday": "1990-01-01",
                    "murderer": False,
                    "accomplice": False,
                    "is_host": True,
                    "hand_count": 3,
                    "hand_cards": [
                        {
                            "card_id": 101,
                            "game_id": 1,
                            "player_id": 1,
                            "card_type": "detective",
                            "description": "Detective #1",
                            "discarded": False
                        }
                    ]
                }
            ]
        }
        
        with patch("app.api.rest.endpoints.get_game_started_logic", return_value=mock_response):
            response = client.get("/partida/1/iniciada")
            
            assert response.status_code == 200
            data = response.json()
            assert data["game_id"] == 1
            assert data["state"] == "in_progress"

    def test_get_partida_iniciada_no_existe(self, client):
        """Test cuando la partida no existe"""
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404, 
                detail="Partida no encontrada"
            )
            
            response = client.get("/partida/999/iniciada")
            assert response.status_code == 404
            assert "Partida no encontrada" in response.text

    def test_get_partida_no_iniciada(self, client):
        """Test cuando la partida no está iniciada"""
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400, 
                detail="La partida no está en curso"
            )
            
            response = client.get("/partida/1/iniciada")
            assert response.status_code == 400
            assert "no está en curso" in response.text

    def test_get_partida_iniciada_error_interno(self, client):
        """Test cuando hay error interno del servidor"""
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_logic:
            mock_logic.side_effect = Exception("Error de base de datos")
            
            response = client.get("/partida/1/iniciada")
            assert response.status_code == 500
            assert "Error interno" in response.text

    """def test_get_partida_sin_complice(self, client):
        Test partida sin cómplice (menos de 5 jugadores)
        mock_response = {
            "game_id": 2,
            "state": "in_progress",
            "current_turn_player_id": 1,
            "host_id": 1,
            "murderer_player_id": 2,
            "accomplice_player_id": None,
            "total_players": 3,
            "remaining_cards": 20,
            "players": []
        }
        
        with patch("app.api.rest.endpoints.get_game_started_logic", return_value=mock_response):
            response = client.get("/partida/2/iniciada")
            assert response.status_code == 200
            data = response.json()
            assert data["accomplice_player_id"] is None
    """

    def test_get_partida_iniciada_jugador_sin_cartas(self, client):
        """Test cuando un jugador no tiene cartas"""
        mock_response = {
            "game_id": 2,
            "state": "in_progress",
            "current_turn_player_id": 1,
            "host_id": 1,
            "murderer_player_id": 2,
            "accomplice_player_id": None,
            "total_players": 2,
            "remaining_cards": 10,
            "players": [
                {
                    "player_id": 1,
                    "name": "Jugador1",
                    "avatar": "avatar1",
                    "murderer": False,
                    "accomplice": False,
                    "is_host": True,
                    "hand_count": 0,
                    "hand_cards": []
                }
            ]
        }
        
        with patch("app.api.rest.endpoints.get_game_started_logic", return_value=mock_response):
            response = client.get("/partida/2/iniciada")
            assert response.status_code == 200
            data = response.json()
            player = data["players"][0]
            assert player["hand_count"] == 0
            assert player["hand_cards"] == []

class TestPartidaIniciadaLogicUnit:
    """Tests unitarios para la función get_game_started_logic"""
    
    def test_get_partida_iniciada_logic_exitosa(self, mock_db):
        """Test lógica exitosa con jugadores y cartas"""
        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = 2
        mock_game.host_id = 1
        
        # Mock de los jugadores
        mock_player1 = MagicMock()
        mock_player1.player_id = 1
        mock_player1.name = "Ana"
        mock_player1.avatar = "avatar1"
        mock_player1.birthday = "1990-01-01"
        mock_player1.murderer = False
        mock_player1.accomplice = False
        
        mock_player2 = MagicMock()
        mock_player2.player_id = 2
        mock_player2.name = "Carlos"
        mock_player2.avatar = "avatar2"
        mock_player2.birthday = "1992-05-15"
        mock_player2.murderer = False
        mock_player2.accomplice = False
        
        mock_player3 = MagicMock()
        mock_player3.player_id = 3
        mock_player3.name = "Maria"
        mock_player3.avatar = "avatar3"
        mock_player3.birthday = "1988-11-20"
        mock_player3.murderer = True
        mock_player3.accomplice = False
        
        # Mock de las cartas
        mock_card1 = MagicMock(spec=Card)
        mock_card1.card_id = 101
        mock_card1.game_id = 1
        mock_card1.player_id = 1
        mock_card1.card_type = "detective"
        mock_card1.description = "Detective #1"
        mock_card1.discarded = False
        
        mock_card2 = MagicMock(spec=Card)
        mock_card2.card_id = 102
        mock_card2.game_id = 1
        mock_card2.player_id = 1
        mock_card2.card_type = "event"
        mock_card2.description = "Evento #1"
        mock_card2.discarded = False
        
        # Mock de los servicios
        mock_game_service = MagicMock()
        mock_game_service.remaining_cards.return_value = 15
        
        # Configurar los mocks
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            [mock_player1, mock_player2, mock_player3],  # Jugadores
            [mock_card1, mock_card2]                     # Cartas
        ]
        
        with patch('app.crud.GameService', return_value=mock_game_service):
            from app.crud import get_game_started_logic
            
            result = get_game_started_logic(1, mock_db)
            
            assert result["game_id"] == 1
            assert result["state"] == "in_progress"
            assert result["current_turn_player_id"] == 2
            assert result["host_id"] == 1
            assert result["murderer_player_id"] == 3
            assert result["accomplice_player_id"] is None
            assert result["total_players"] == 3
            assert result["remaining_cards"] == 15
            
            players = result["players"]
            assert len(players) == 3
            
            # Verificar jugador 1 tiene 2 cartas
            ana = next(p for p in players if p["player_id"] == 1)
            assert ana["hand_count"] == 2
            assert len(ana["hand_cards"]) == 2

    def test_get_partida_iniciada_logic_partida_no_existe(self, mock_db):
        """Test cuando la partida no existe"""
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        from app.crud import get_game_started_logic
        
        with pytest.raises(HTTPException) as exc_info:
            get_game_started_logic(999, mock_db)
        
        assert exc_info.value.status_code == 404
        assert "Partida no encontrada" in exc_info.value.detail

    def test_get_partida_iniciada_logic_no_iniciada(self, mock_db):
        """Test cuando la partida no está en progreso"""
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        
        from app.crud import get_game_started_logic
        
        with pytest.raises(HTTPException) as exc_info:
            get_game_started_logic(1, mock_db)
        
        assert exc_info.value.status_code == 400
        assert "no está en curso" in exc_info.value.detail

    def test_get_partida_iniciada_logic_error_servidor(self, mock_db):
        """Test cuando hay error en el servidor"""
        mock_db.query.side_effect = Exception("Error de conexión a BD")
        
        from app.crud import get_game_started_logic
        
        with pytest.raises(HTTPException) as exc_info:
            get_game_started_logic(1, mock_db)
        
        assert exc_info.value.status_code == 500
        assert "Error al obtener información" in exc_info.value.detail

    def test_get_partida_iniciada_logic_sin_cartas(self, mock_db):
        """Test cuando no hay cartas en la partida"""
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = 1
        mock_game.host_id = 1
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.name = "Jugador1"
        mock_player.avatar = "avatar1"
        mock_player.murderer = False
        mock_player.accomplice = False
        
        mock_game_service = MagicMock()
        mock_game_service.remaining_cards.return_value = 0
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            [mock_player],  # Jugadores
            []              # Cartas vacías
        ]
        
        with patch('app.crud.GameService', return_value=mock_game_service):
            from app.crud import get_game_started_logic
            
            result = get_game_started_logic(1, mock_db)
            
            player = result["players"][0]
            assert player["hand_count"] == 0
            assert player["hand_cards"] == []

    
class TestPartidaIniciadaIntegration:
    """Tests de integración más completos"""
    
    """def test_flujo_completo_partida_iniciada(self, client):
        # Test completo del flujo: crear partida → iniciar partida → obtener info partida iniciada
        
        with patch("app.api.rest.endpoints.create_game_logic") as mock_create:
            mock_create.return_value = {
                "game_id": 100,
                "max_players": 6,
                "min_players": 4,
                "state": "waiting",
                "player_id": 1001,
                "player_name": "HostTest"
            }
            
            partida_data = {
                "game": {"max_players": 6, "min_players": 4},
                "player": {"name": "HostTest", "avatar": "host_avatar"}
            }
            response_create = client.post("/crear_partida/test_ws_id", json=partida_data)
            assert response_create.status_code == 201
        
        with patch("app.api.rest.endpoints.init_game_logic") as mock_init:
            mock_init.return_value = {
                "game_id": 100,
                "state": "in_progress",
                "turn_player_id": 1001,
                "murderer": 1002,
                "accomplice": 1003
            }
            
            response_init = client.put("/iniciar_partida/100")
            assert response_init.status_code == 200
        
        with patch("app.api.rest.endpoints.get_game_started_logic") as mock_started:
            mock_started.return_value = {
                "game_id": 100,
                "state": "in_progress",
                "current_turn_player_id": 1001,
                "host_id": 1001,
                "murderer_player_id": 1002,
                "accomplice_player_id": 1003,
                "total_players": 4,
                "remaining_cards": 18,
                "players": [
                    {
                        "player_id": 1001,
                        "name": "HostTest",
                        "avatar": "host_avatar",
                        "murderer": False,
                        "accomplice": False,
                        "is_host": True,
                        "hand_count": 6,
                        "hand_cards": []
                    }
                ]
            }
            
            response_started = client.get("/partida/100/iniciada")
            assert response_started.status_code == 200
            data = response_started.json()
            assert data["state"] == "in_progress"
        """

if __name__ == "__main__":
    pytest.main([__file__, "-v"])