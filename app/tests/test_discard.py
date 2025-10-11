# tests/test_discard_complete.py
import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, AsyncMock, patch
from main import app
from app.schemas import DiscardRequest
from app.database import get_db
from fastapi import HTTPException

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

class TestDiscardEndpointComplete:
    """Suite COMPLETA de tests para el endpoint /descartar"""

    def test_descartar_exitoso(self, client):
        discard_data = DiscardRequest(player_id=1, game_id=1, card_ids=[2, 3])
        
        mock_response = {
            "player_id": 1,
            "game_id": 1,
            "discarded_cards": [],
            "remaining_hand": [],
            "message": "Se descartaron 2 cartas correctamente"
        }

        with patch("app.api.rest.endpoints.discard_cards_logic", return_value=mock_response) as mock_logic:
            response = client.put("/descartar", json=discard_data.model_dump())
            assert response.status_code == 200
            mock_logic.assert_called_once()

    def test_descartar_jugador_no_existe(self, client):
        discard_data = DiscardRequest(player_id=999, game_id=1, card_ids=[1])
        
        with patch("app.api.rest.endpoints.discard_cards_logic") as mock_logic:
            # Simular que el jugador no existe
            mock_logic.side_effect = HTTPException(
                status_code=404, 
                detail="Jugador no encontrado"
            )
            
            response = client.put("/descartar", json=discard_data.model_dump())
            assert response.status_code == 404
            assert "Jugador no encontrado" in response.text

    def test_descartar_esquema_invalido(self, client):
        # Datos mal formados - FastAPI debería rechazarlos automáticamente
        invalid_data = {
            "player_id": "no_es_numero",  # Debería ser int
            "game_id": "tampoco_es_numero", 
            "card_ids": "no_es_lista"  # Debería ser List[int]
        }
        
        response = client.put("/descartar", json=invalid_data)
        assert response.status_code == 422  # Unprocessable Entity
        assert "detail" in response.json()

    def test_descartar_cartas_invalidas(self, client):
        discard_data = DiscardRequest(player_id=1, game_id=1, card_ids=[999, 1000])
        
        with patch("app.api.rest.endpoints.discard_cards_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400,
                detail="Algunas cartas no son válidas para descartar"
            )
            
            response = client.put("/descartar", json=discard_data.model_dump())
            assert response.status_code == 400
            assert "cartas no son válidas" in response.text

    def test_descartar_lista_vacia(self, client):
        discard_data = DiscardRequest(player_id=1, game_id=1, card_ids=[])
        
        with patch("app.api.rest.endpoints.discard_cards_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400,
                detail="Debe proporcionar al menos una carta para descartar"
            )
            
            response = client.put("/descartar", json=discard_data.model_dump())
            assert response.status_code == 400

    def test_descartar_error_interno(self, client):
        discard_data = DiscardRequest(player_id=1, game_id=1, card_ids=[1, 2])
        
        with patch("app.api.rest.endpoints.discard_cards_logic") as mock_logic:
            mock_logic.side_effect = Exception("Error inesperado en la base de datos")
            
            response = client.put("/descartar", json=discard_data.model_dump())
            assert response.status_code == 500
            assert "Error interno" in response.text

    def test_descartar_con_datos_reales(self, client):
        discard_data = DiscardRequest(player_id=1, game_id=1, card_ids=[101, 102])
        
        mock_response = {
            "player_id": 1,
            "game_id": 1,
            "discarded_cards": [
                {
                    "card_id": 101,
                    "card_type": "arma",
                    "description": "Candelabro"
                },
                {
                    "card_id": 102, 
                    "card_type": "lugar",
                    "description": "Sala de billar"
                }
            ],
            "remaining_hand": [
                {
                    "card_id": 103,
                    "card_type": "sospechoso", 
                    "description": "Srta. Escarlata"
                }
            ],
            "message": "Se descartaron 2 cartas correctamente"
        }

        with patch("app.api.rest.endpoints.discard_cards_logic", return_value=mock_response):
            response = client.put("/descartar", json=discard_data.model_dump())
            assert response.status_code == 200
            data = response.json()
            assert len(data["discarded_cards"]) == 2
            assert len(data["remaining_hand"]) == 1
            assert data["message"] == "Se descartaron 2 cartas correctamente"

class TestDiscardLogicUnit:
    """Tests unitarios de la lógica de negocio"""
    
    @pytest.mark.asyncio
    async def test_discard_logic_exitosa(self):
        from app.crud import discard_cards_logic

        discard_data = {"player_id": 1, "game_id": 1, "card_ids": [1, 2]}

        mock_db = MagicMock()
        mock_player = MagicMock()
        mock_cards = [MagicMock(), MagicMock()]

        mock_db.query.return_value.filter.return_value.first.return_value = mock_player
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        # Mockea el manager.broadcast para evitar errores de serialización
        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await discard_cards_logic(discard_data, mock_db)
            assert "player_id" in result and result["player_id"] == 1
            assert "game_id" in result and result["game_id"] == 1
            assert "remaining_hand" in result and isinstance(result["remaining_hand"], list)