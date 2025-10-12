# test_play_card.py
import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, AsyncMock, patch
from main import app
from app.schemas import PlayCardRequest
from app.database import get_db
from fastapi import HTTPException, status

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

class TestPlayCardEndpoint:
    """Tests para el endpoint /jugar_carta"""

    def test_jugar_carta_exitoso(self, client):
        """Test jugar carta exitosamente"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[101])
        
        mock_response = {
            "message": "Delay Murderer Escape - Por implementar",
            "event_executed": "delay_murderer_escape", 
            "game_id": 1,
            "player_id": 1,
            "additional_data": {}
        }

        with patch("app.api.rest.endpoints.play_card_logic", return_value=mock_response) as mock_logic:
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 200
            mock_logic.assert_called_once()
            
            data = response.json()
            assert data["message"] == "Delay Murderer Escape - Por implementar"
            assert data["event_executed"] == "delay_murderer_escape"
            assert data["game_id"] == 1
            assert data["player_id"] == 1

    def test_jugar_carta_no_encontrada(self, client):
        """Test jugar carta que no existe o no está en la mano del jugador"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[999])
        
        with patch("app.api.rest.endpoints.play_card_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404, 
                detail="Carta no encontrada o no está en tu mano"
            )
            
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 404
            assert "Carta no encontrada" in response.text

    def test_jugar_carta_no_es_tu_turno(self, client):
        """Test jugar carta cuando no es el turno del jugador"""
        play_data = PlayCardRequest(player_id=2, game_id=1, card_ids=[101])
        
        with patch("app.api.rest.endpoints.play_card_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400,
                detail="No es tu turno"
            )
            
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 400
            assert "No es tu turno" in response.text

    def test_jugar_carta_partida_no_encontrada(self, client):
        """Test jugar carta en partida que no existe"""
        play_data = PlayCardRequest(player_id=1, game_id=999, card_ids=[101])
        
        with patch("app.api.rest.endpoints.play_card_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404,
                detail="Partida no encontrada"
            )
            
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 404
            assert "Partida no encontrada" in response.text

    def test_jugar_carta_evento_no_encontrado(self, client):
        """Test jugar carta con descripción que no tiene handler"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[101])
        
        with patch("app.api.rest.endpoints.play_card_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404,
                detail="Evento no encontrado para la carta con descripción: 99"
            )
            
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 404
            assert "Evento no encontrado" in response.text

    def test_jugar_carta_error_interno(self, client):
        """Test error interno del servidor"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[101])
        
        with patch("app.api.rest.endpoints.play_card_logic") as mock_logic:
            mock_logic.side_effect = Exception("Error inesperado en la base de datos")
            
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 500
            assert "Error interno" in response.text

    def test_jugar_carta_esquema_invalido(self, client):
        """Test con datos mal formados"""
        invalid_data = {
            "player_id": "no_es_numero",
            "game_id": "tampoco_es_numero", 
            "card_ids": "tampoco"
        }
        
        response = client.put("/jugar_carta", json=invalid_data)
        assert response.status_code == 422  # Unprocessable Entity

class TestPlayCardLogicUnit:
    """Tests unitarios de la lógica de play_card_logic"""
    
    @pytest.mark.asyncio
    async def test_play_card_logic_exitosa_delay_murderer_escape(self):
        """Test play_card_logic exitoso con carta 'Delay Murderer Escape'"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "23"  # Delay Murderer Escape
        
        # Mock de partida existente
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1  # Es el turno del jugador
        
        # Configurar mocks de base de datos para play_card_logic
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_card,  # Para la consulta de carta en play_card_logic
            mock_game   # Para la consulta de partida en play_card_logic
        ]
        
        # Mock para Deck (posición de descarte)
        mock_max_pos = MagicMock()
        mock_max_pos.__getitem__.return_value = 5  # position_discard máximo actual
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

        # Mock adicional para la consulta que hace play_delay_murderer_escape
        mock_card_for_event = MagicMock()
        mock_card_for_event.card_id = 101
        mock_card_for_event.discarded = False

        # Ejecutar la función con mock de la función específica del evento
        with patch("app.crud.manager.broadcast", new=AsyncMock()), \
             patch("app.crud.play_delay_murderer_escape", new=AsyncMock(return_value={
                 "event_name": "delay_murderer_escape", 
                 "message": "Delay Murderer Escape - Por implementar"
             })):
            
            result = await play_card_logic(play_data, mock_db)
            
            # Verificaciones
            assert result["message"] == "Delay Murderer Escape - Por implementar"
            assert result["event_executed"] == "delay_murderer_escape"
            assert result["game_id"] == 1
            assert result["player_id"] == 1
            assert "additional_data" in result
            
            # Verificar que se marcó la carta como descartada
            assert mock_db.add.called
            mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_card_logic_carta_no_encontrada(self):
        """Test play_card_logic cuando la carta no existe"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 1, 
            "card_ids": [999]  # Carta que no existe
        }

        mock_db = MagicMock()
        
        # Configurar mock para retornar None (carta no encontrada)
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 404
        assert "Carta no encontrada" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_card_logic_no_es_tu_turno(self):
        """Test play_card_logic cuando no es el turno del jugador"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 2,  # Jugador que NO tiene el turno
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 2
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "23"
        
        # Mock de partida donde el turno es de otro jugador
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1  # Turno del jugador 1, no del 2
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_card,
            mock_game
        ]
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "No es tu turno" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_card_logic_partida_no_encontrada(self):
        """Test play_card_logic cuando la partida no existe"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 999,  # Partida que no existe
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 999
        mock_card.discarded = False
        mock_card.description = "23"
        
        # Mock de partida que no existe
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_card,  # Carta encontrada
            None       # Partida no encontrada
        ]
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 404
        assert "Partida no encontrada" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_card_logic_evento_no_encontrado(self):
        """Test play_card_logic con descripción que no tiene handler"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta con descripción que no tiene handler
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "99"  # Descripción sin handler
        
        # Mock de partida existente
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_card,
            mock_game
        ]
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 404
        assert "Evento no encontrado" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_card_logic_diferentes_eventos(self):
        """Test play_card_logic con diferentes tipos de eventos"""
        from app.crud import play_card_logic

        # Mapeo de descripciones a nombres de eventos esperados
        test_cases = [
            ("17", "cards_off_the_table", "Cards Off The Table - Por implementar"),
            ("18", "another_victim", "Another Victim - Por implementar"), 
            ("20", "look_into_ashes", "Look Into Ashes - Por implementar"),
            ("22", "and_then_there_was_one_more", "And Then There Was One More - Por implementar"),
            ("23", "delay_murderer_escape", "Delay Murderer Escape - Por implementar"),
            ("24", "early_train_to_paddington", "Early Train To Paddington - Por implementar")
        ]

        for description, expected_event, expected_message in test_cases:
            play_data = {
                "player_id": 1, 
                "game_id": 1, 
                "card_ids": [101]
            }

            mock_db = MagicMock()
            
            # Mock de carta con descripción específica
            mock_card = MagicMock()
            mock_card.card_id = 101
            mock_card.player_id = 1
            mock_card.game_id = 1
            mock_card.discarded = False
            mock_card.description = description
            
            # Mock de partida existente
            mock_game = MagicMock()
            mock_game.game_id = 1
            mock_game.turn_player_id = 1
            
            mock_db.query.return_value.filter.return_value.first.side_effect = [
                mock_card,
                mock_game
            ]
            
            # Mock para Deck
            mock_max_pos = MagicMock()
            mock_max_pos.__getitem__.return_value = 5
            mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

            # Mock de la función específica del evento
            event_function_name = f"play_{expected_event}"
            
            # Ejecutar la función con mock de la función específica
            with patch("app.crud.manager.broadcast", new=AsyncMock()), \
                 patch(f"app.crud.{event_function_name}", new=AsyncMock(return_value={
                     "event_name": expected_event,
                     "message": expected_message
                 })):
                
                result = await play_card_logic(play_data, mock_db)
                
                # Verificar que se ejecutó el evento correcto
                assert result["event_executed"] == expected_event
                assert result["message"] == expected_message
                assert result["game_id"] == 1
                assert result["player_id"] == 1

    @pytest.mark.asyncio
    async def test_play_card_logic_error_durante_ejecucion(self):
        """Test play_card_logic cuando ocurre error durante la ejecución del evento"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "23"
        
        # Mock de partida existente
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_card,
            mock_game
        ]
        
        # Mock que simula error durante el commit
        mock_db.commit.side_effect = Exception("Error de base de datos")
        mock_db.rollback = MagicMock()

        # Mock de la función del evento
        with patch("app.crud.manager.broadcast", new=AsyncMock()), \
             patch("app.crud.play_delay_murderer_escape", new=AsyncMock(return_value={
                 "event_name": "delay_murderer_escape",
                 "message": "Delay Murderer Escape - Por implementar"
             })):
            
            # Verificar que lanza excepción
            with pytest.raises(HTTPException) as exc_info:
                await play_card_logic(play_data, mock_db)
                
            assert exc_info.value.status_code == 500
            assert "Error al jugar la carta" in str(exc_info.value.detail)
            mock_db.rollback.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_card_logic_carta_ya_descartada(self):
        """Test play_card_logic cuando la carta ya está descartada"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta que YA está descartada
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = True  # Ya descartada
        mock_card.description = "23"
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_card
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 400

    @pytest.mark.asyncio 
    async def test_play_card_logic_carta_de_otro_jugador(self):
        """Test play_card_logic cuando la carta pertenece a otro jugador"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1,  # Jugador 1 intentando jugar carta del jugador 2
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta que pertenece a OTRO jugador
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 2  # Pertenece al jugador 2, no al 1
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "23"
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_card
        
        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_play_card_logic_event_handler_error(self):
        """Test play_card_logic cuando la función del evento lanza una excepción"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1, 
            "game_id": 1, 
            "card_ids": [101]
        }

        mock_db = MagicMock()
        
        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "23"
        
        # Mock de partida existente
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_card,
            mock_game
        ]

        # Mock de la función del evento que lanza una excepción
        with patch("app.crud.manager.broadcast", new=AsyncMock()), \
             patch("app.crud.play_delay_murderer_escape", 
                   new=AsyncMock(side_effect=Exception("Error en el evento"))):
            
            # Verificar que lanza excepción
            with pytest.raises(HTTPException) as exc_info:
                await play_card_logic(play_data, mock_db)
                
            assert exc_info.value.status_code == 500
            assert "Error al jugar la carta" in str(exc_info.value.detail)
            mock_db.rollback.assert_called_once()