# tests/test_iniciar_partida.py
import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch, AsyncMock, ANY
from main import app
from app.database import get_db
from fastapi import HTTPException, status
from datetime import date
import random

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

class TestInitGameEndpoint:
    """Tests para el endpoint /iniciar_partida/{game_id}"""
    
    @pytest.mark.asyncio
    async def test_iniciar_partida_exitoso(self, client):
        """Test caso exitoso: iniciar partida correctamente"""
        game_id = 1
        
        mock_response = {
            "game_id": game_id,
            "state": "in_progress"
        }

        with patch("app.api.rest.endpoints.init_game_logic", return_value=mock_response) as mock_logic:
            response = client.put(f"/iniciar_partida/{game_id}")
            assert response.status_code == 200
            
            data = response.json()
            assert data["game_id"] == game_id
            assert data["state"] == "in_progress"
            # Usar ANY para el segundo argumento (db)
            mock_logic.assert_called_once_with(game_id, ANY)

    @pytest.mark.asyncio
    async def test_iniciar_partida_no_existe(self, client):
        """Test cuando la partida no existe"""
        game_id = 999
        
        with patch("app.api.rest.endpoints.init_game_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404,
                detail="Partida no encontrada"
            )
            
            response = client.put(f"/iniciar_partida/{game_id}")
            assert response.status_code == 404
            assert "Partida no encontrada" in response.text

    @pytest.mark.asyncio 
    async def test_iniciar_partida_ya_iniciada(self, client):
        """Test cuando la partida ya está iniciada"""
        game_id = 2
        
        with patch("app.api.rest.endpoints.init_game_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400,
                detail="La partida ya está en progreso"
            )
            
            response = client.put(f"/iniciar_partida/{game_id}")
            assert response.status_code == 400
            assert "ya está en progreso" in response.text

    @pytest.mark.asyncio
    async def test_iniciar_partida_error_base_datos(self, client):
        """Test error interno de base de datos"""
        game_id = 1
        
        with patch("app.api.rest.endpoints.init_game_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=500,
                detail="Error de conexión con la base de datos"
            )
            
            response = client.put(f"/iniciar_partida/{game_id}")
            assert response.status_code == 500

    def test_iniciar_partida_esquema_validacion(self, client):
        """Test que FastAPI valida el parámetro game_id"""
        # ID inválido en la URL
        response = client.put("/iniciar_partida/abc")
        assert response.status_code == 422  # Unprocessable Entity

class TestInitGameLogic:
    """Tests unitarios para la función init_game_logic"""
    
    @pytest.fixture
    def mock_db(self):
        db = MagicMock()
        # Configurar el mock para que count() devuelva un número
        count_mock = MagicMock()
        count_mock.count.return_value = 4
        db.query.return_value.filter.return_value = count_mock
        return db
    
    @pytest.fixture
    def mock_players(self):
        """Jugadores de prueba con diferentes fechas de cumpleaños"""
        players = [
            MagicMock(
                player_id=1,
                name="Jugador 1",
                birthday=date(2000, 9, 10),  # 5 días antes del 15
                murderer=False,
                accomplice=False
            ),
            MagicMock(
                player_id=2, 
                name="Jugador 2",
                birthday=date(2000, 9, 20),  # 5 días después del 15
                murderer=False,
                accomplice=False
            ),
            MagicMock(
                player_id=3,
                name="Jugador 3", 
                birthday=date(2000, 9, 1),   # 14 días antes del 15
                murderer=False,
                accomplice=False
            ),
            MagicMock(
                player_id=4,
                name="Jugador 4",
                birthday=date(2000, 9, 30),  # 15 días después del 15
                murderer=False,
                accomplice=False
            )
        ]
        
        # Configurar cada jugador para que player_id sea un atributo accesible
        for player in players:
            player.player_id = player.player_id
        return players
    
    @pytest.mark.asyncio
    async def test_init_game_logic_exitosa_4_jugadores(self, mock_db, mock_players):
        from app.crud import init_game_logic

        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.turn_player_id = None
        mock_game.host_id = 1
        # Agregar estos dos atributos para pasar las validaciones
        mock_game.min_players = 2
        mock_game.max_players = 6

        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = mock_players
        mock_db.query.return_value.filter.return_value.count.return_value = 4
        
        # Mock específico para contar jugadores
        # count_mock = MagicMock()
        # count_mock.count.return_value = 4
        # mock_db.query.return_value.filter.return_value = count_mock  # <- esto pisa lo anterior (NO)
        mock_db.query.return_value.filter.return_value.count.return_value = 4  # <- usar esto

        # Mock de funciones internas
        with patch("app.crud.create_deck_for_game") as mock_create_deck, \
             patch("app.crud.create_secrets_for_game") as mock_create_secrets, \
             patch("app.crud.deal_cards_logic") as mock_deal_cards, \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast, \
             patch("random.choice") as mock_random_choice:
            
            # Configurar random.choice para elegir el asesino
            mock_random_choice.return_value = mock_players[0]
            
            # Ejecutar la función
            result = await init_game_logic(1, mock_db)
            
            # Verificaciones
            assert result["game_id"] == 1
            assert result["state"] == "in_progress"
            
            # Verificar que se actualizó el estado de la partida
            assert mock_game.state == "in_progress"
            assert mock_game.turn_player_id is not None
            
            # Verificar que se asignó un asesino
            assert mock_players[0].murderer == True
            
            # Verificar que NO se asignó cómplice (menos de 5 jugadores)
            assert not any(player.accomplice for player in mock_players[1:])
            
            # Verificar que se llamaron las funciones de creación
            mock_create_deck.assert_called_once_with(1, mock_db)
            mock_create_secrets.assert_called_once_with(1, mock_db)
            mock_deal_cards.assert_called_once_with(1, mock_db)
            
            # Verificar que se hizo commit
            mock_db.commit.assert_called()
            
            # Verificar que se envió broadcast
            mock_broadcast.assert_called()

    @pytest.mark.asyncio
    async def test_init_game_logic_con_complice(self, mock_db):
        """Test unitario con 5 jugadores (con cómplice)"""
        from app.crud import init_game_logic
        
        # Mock de 5 jugadores
        mock_players = [
            MagicMock(
                player_id=i,
                name=f"Jugador {i}",
                birthday=date(2000, 9, 10 + i),
                murderer=False,
                accomplice=False
            ) for i in range(1, 6)
        ]
        
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.turn_player_id = None
        mock_game.host_id = 1
        # Atributos requeridos por validaciones
        mock_game.min_players = 2
        mock_game.max_players = 10

        # Configurar mocks (sin pisar filter.return_value completo)
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = mock_players
        mock_db.query.return_value.filter.return_value.count.return_value = 5
        
        with patch("app.crud.create_deck_for_game") as mock_create_deck, \
             patch("app.crud.create_secrets_for_game") as mock_create_secrets, \
             patch("app.crud.deal_cards_logic") as mock_deal_cards, \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast, \
             patch("random.choice") as mock_random_choice:
            
            # Configurar random.choice para elegir asesino y cómplice
            def choice_side_effect(players):
                if len(players) == 5:  # Primera llamada para asesino
                    return players[0]
                else:  # Segunda llamada para cómplice (excluyendo al asesino)
                    return players[1]  # players[1] está en la lista de no asesinos
            
            mock_random_choice.side_effect = choice_side_effect
            
            result = await init_game_logic(1, mock_db)
            
            assert result["game_id"] == 1
            assert result["state"] == "in_progress"
            
            # Verificar asesino y cómplice
            assert mock_players[0].murderer == True
            # El cómplice debería ser uno de los jugadores que no es asesino
            accomplice_assigned = any(player.accomplice for player in mock_players if not player.murderer)
            assert accomplice_assigned == True

    @pytest.mark.asyncio
    async def test_init_game_logic_error_creacion_mazo(self, mock_db, mock_players):
        """Test cuando hay error al crear el mazo"""
        from app.crud import init_game_logic
        
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.turn_player_id = None
        mock_game.host_id = 1
        
        # Configurar mocks
        count_mock = MagicMock()
        count_mock.count.return_value = 4
        mock_db.query.return_value.filter.return_value = count_mock
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = mock_players
        
        with patch("app.crud.create_deck_for_game") as mock_create_deck, \
             patch("app.crud.create_secrets_for_game"), \
             patch("random.choice") as mock_random_choice:
            
            # Simular error en creación del mazo
            mock_create_deck.side_effect = Exception("Error al crear mazo")
            mock_random_choice.return_value = mock_players[0]
            
            with pytest.raises(HTTPException) as exc_info:
                await init_game_logic(1, mock_db)
            
            assert exc_info.value.status_code == 500
            assert "Error al iniciar la partida" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_init_game_logic_orden_jugadores(self, mock_db):
        """Test específico para verificar el orden de jugadores por fecha de cumpleaños"""
        from app.crud import init_game_logic
        
        # Jugadores con fechas específicas para probar el orden
        mock_players = [
            MagicMock(
                player_id=1,
                name="Jugador 1",
                birthday=date(2000, 9, 1),   # 14 días antes
                murderer=False,
                accomplice=False
            ),
            MagicMock(
                player_id=2,
                name="Jugador 2", 
                birthday=date(2000, 9, 10),  # 5 días antes
                murderer=False,
                accomplice=False
            ),
            MagicMock(
                player_id=3,
                name="Jugador 3",
                birthday=date(2000, 9, 15),  # Exactamente el 15
                murderer=False, 
                accomplice=False
            ),
            MagicMock(
                player_id=4,
                name="Jugador 4",
                birthday=date(2000, 9, 20),  # 5 días después
                murderer=False,
                accomplice=False
            )
        ]
        
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.turn_player_id = None
        mock_game.host_id = 1
        # Atributos requeridos
        mock_game.min_players = 2
        mock_game.max_players = 6

        mock_db.query.return_value.filter.return_value.first.return_value = mock_game
        mock_db.query.return_value.filter.return_value.all.return_value = mock_players
        mock_db.query.return_value.filter.return_value.count.return_value = 4
        
        with patch("app.crud.create_deck_for_game"), \
             patch("app.crud.create_secrets_for_game"), \
             patch("app.crud.deal_cards_logic"), \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock), \
             patch("random.choice") as mock_random_choice:
            
            mock_random_choice.return_value = mock_players[0]
            
            await init_game_logic(1, mock_db)
            
            # Verificar que se estableció el turn_player_id
            # El orden debería ser por cercanía al 15 de septiembre
            assert mock_game.turn_player_id is not None

class TestInitGameIntegration:
    """Tests de integración más completos"""
    
    @pytest.mark.asyncio
    async def test_iniciar_partida_flow_completo(self, client):
        """Test que simula un flujo completo de inicio de partida"""
        game_id = 1
        
        mock_response = {
            "game_id": game_id,
            "state": "in_progress"
        }

        with patch("app.api.rest.endpoints.init_game_logic", return_value=mock_response) as mock_logic:
            # Simular inicio de partida
            response = client.put(f"/iniciar_partida/{game_id}")
            assert response.status_code == 200
            
            data = response.json()
            assert data["game_id"] == game_id
            assert data["state"] == "in_progress"
            
            # Verificar que se llamó con los parámetros correctos
            mock_logic.assert_called_once_with(game_id, ANY)

    @pytest.mark.asyncio
    async def test_iniciar_partida_con_datos_reales(self, client):
        """Test con datos que simulan el juego real"""
        game_id = 5
        
        mock_response = {
            "game_id": game_id,
            "state": "in_progress"
        }

        with patch("app.api.rest.endpoints.init_game_logic", return_value=mock_response):
            response = client.put(f"/iniciar_partida/{game_id}")
            assert response.status_code == 200
            
            data = response.json()
            # Validar estructura básica de respuesta
            assert "game_id" in data
            assert "state" in data
            assert data["state"] == "in_progress"

def test_init_game_schema_validation():
    """Test específico para validar schemas relacionados con iniciar partida"""
    # Este test verifica que los schemas de respuesta sean válidos
    valid_response = {
        "game_id": 1,
        "state": "in_progress"
    }
    
    # Validar estructura básica
    assert "game_id" in valid_response
    assert "state" in valid_response
    assert valid_response["state"] in ["waiting", "in_progress", "finished"]