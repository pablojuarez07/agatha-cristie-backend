# tests/test_seleccionar_carta_endpoint.py

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from main import app
from app.schemas import CardSelectionRequest
from app.database import get_db
from fastapi import HTTPException

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

class TestSeleccionarCartaEndpoint:
    """Test suite para el endpoint /seleccionar_carta_evento"""

    def test_seleccionar_carta_exitoso(self, client):
        """Test exitoso de selección de carta"""
        selection_data = CardSelectionRequest(
            player_id=1,
            game_id=1,
            selected_card_id=2,
            event_name="look_into_ashes",
            available_cards=[
                {
                    "card_id": 1,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "detective",
                    "description": "7",
                    "discarded": True
                },
                {
                    "card_id": 2,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "event",
                    "description": "23",
                    "discarded": True
                }
            ]
        )

        mock_response = {
            "message": "Carta seleccionada exitosamente en look_into_ashes",
            "game_id": 1,
            "player_id": 1,
            "selected_card": {
                "card_id": 2,
                "game_id": 1,
                "player_id": 1,
                "card_type": "event",
                "description": "23",
                "discarded": False
            },
            "remaining_hand": [
                {
                    "card_id": 3,
                    "game_id": 1,
                    "player_id": 1,
                    "card_type": "detective",
                    "description": "8",
                    "discarded": False
                }
            ],
            "discarded_cards": [
                {
                    "card_id": 1,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "detective",
                    "description": "7",
                    "discarded": True
                }
            ]
        }

        with patch("app.api.rest.endpoints.process_card_selection_logic", return_value=mock_response) as mock_logic:
            response = client.put("/seleccionar_carta_evento", json=selection_data.model_dump())
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["message"] == "Carta seleccionada exitosamente en look_into_ashes"
            assert data["game_id"] == 1
            assert data["player_id"] == 1
            assert data["selected_card"]["card_id"] == 2
            assert len(data["remaining_hand"]) == 1
            assert len(data["discarded_cards"]) == 1
            
            mock_logic.assert_called_once()

    def test_seleccionar_carta_card_not_available(self, client):
        """Test cuando la carta seleccionada no está disponible"""
        selection_data = CardSelectionRequest(
            player_id=1,
            game_id=1,
            selected_card_id=999,  # Carta no disponible
            event_name="look_into_ashes",
            available_cards=[
                {
                    "card_id": 1,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "detective",
                    "description": "7",
                    "discarded": True
                }
            ]
        )

        with patch("app.api.rest.endpoints.process_card_selection_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400,
                detail="La carta seleccionada no está disponible"
            )
            
            response = client.put("/seleccionar_carta_evento", json=selection_data.model_dump())
            
            assert response.status_code == 400
            assert "La carta seleccionada no está disponible" in response.text

    def test_seleccionar_carta_player_not_found(self, client):
        """Test cuando el jugador no existe"""
        selection_data = CardSelectionRequest(
            player_id=999,  # Jugador no existe
            game_id=1,
            selected_card_id=1,
            event_name="look_into_ashes",
            available_cards=[]
        )

        with patch("app.api.rest.endpoints.process_card_selection_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404,
                detail="Jugador no encontrado"
            )
            
            response = client.put("/seleccionar_carta_evento", json=selection_data.model_dump())
            
            assert response.status_code == 404
            assert "Jugador no encontrado" in response.text

    def test_seleccionar_carta_invalid_schema(self, client):
        """Test con datos mal formados"""
        invalid_data = {
            "player_id": "no_es_numero",
            "game_id": "tampoco_es_numero",
            "selected_card_id": "tampoco",
            "available_cards": "no_es_lista"
        }
        
        response = client.put("/seleccionar_carta_evento", json=invalid_data)
        assert response.status_code == 422  # Unprocessable Entity

    def test_seleccionar_carta_internal_error(self, client):
        """Test error interno del servidor"""
        selection_data = CardSelectionRequest(
            player_id=1,
            game_id=1,
            selected_card_id=1,
            event_name="look_into_ashes",
            available_cards=[]
        )

        with patch("app.api.rest.endpoints.process_card_selection_logic") as mock_logic:
            mock_logic.side_effect = Exception("Error inesperado")

            response = client.put("/seleccionar_carta_evento", json=selection_data.model_dump())

            assert response.status_code == 500
            # CAMBIAR el mensaje esperado
            assert "Error al seleccionar carta" in response.text

    def test_seleccionar_carta_default_event_name(self, client):
        """Test con event_name por defecto"""
        selection_data = {
            "player_id": 1,
            "game_id": 1,
            "selected_card_id": 1,
            "available_cards": []
        }

        # CORREGIR el mock response para que tenga la estructura correcta
        mock_response = {
            "message": "Carta seleccionada exitosamente",
            "game_id": 1,
            "player_id": 1,
            "selected_card": {
                "card_id": 1,
                "game_id": 1,
                "player_id": 1, 
                "card_type": "detective",
                "description": "7",
                "discarded": False
            },
            "remaining_hand": [],
            "discarded_cards": []
        }

        with patch("app.api.rest.endpoints.process_card_selection_logic", return_value=mock_response) as mock_logic:
            response = client.put("/seleccionar_carta_evento", json=selection_data)
            
            assert response.status_code == 200
            # Verificar que se llamó con event_name por defecto
            call_args = mock_logic.call_args[0][0]  # Primer argumento (dict)
            assert call_args["event_name"] == "card_selection"

    def test_seleccionar_carta_with_real_data(self, client):
        """Test con datos realistas del juego"""
        selection_data = CardSelectionRequest(
            player_id=1,
            game_id=1,
            selected_card_id=45,
            event_name="look_into_ashes",
            available_cards=[
                {
                    "card_id": 45,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "detective",
                    "description": "14",  # Harley Quin Wildcard
                    "discarded": True
                },
                {
                    "card_id": 67,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "event",
                    "description": "23",  # Delay Murderer Escape
                    "discarded": True
                },
                {
                    "card_id": 89,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "not_so_fast",
                    "description": "16",
                    "discarded": True
                }
            ]
        )

        mock_response = {
            "message": "Carta seleccionada exitosamente en look_into_ashes",
            "game_id": 1,
            "player_id": 1,
            "selected_card": {
                "card_id": 45,
                "game_id": 1,
                "player_id": 1,
                "card_type": "detective",
                "description": "14",
                "discarded": False
            },
            "remaining_hand": [
                {
                    "card_id": 12,
                    "game_id": 1,
                    "player_id": 1,
                    "card_type": "detective",
                    "description": "7",
                    "discarded": False
                },
                {
                    "card_id": 45,
                    "game_id": 1,
                    "player_id": 1,
                    "card_type": "detective",
                    "description": "14",
                    "discarded": False
                }
            ],
            "discarded_cards": [
                {
                    "card_id": 67,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "event",
                    "description": "23",
                    "discarded": True
                },
                {
                    "card_id": 89,
                    "game_id": 1,
                    "player_id": None,
                    "card_type": "not_so_fast",
                    "description": "16",
                    "discarded": True
                }
            ]
        }

        with patch("app.api.rest.endpoints.process_card_selection_logic", return_value=mock_response):
            response = client.put("/seleccionar_carta_evento", json=selection_data.model_dump())
            
            assert response.status_code == 200
            data = response.json()
            
            # Verificar estructura de respuesta
            assert "selected_card" in data
            assert "remaining_hand" in data
            assert "discarded_cards" in data
            assert data["selected_card"]["card_id"] == 45
            assert data["selected_card"]["player_id"] == 1  # Ahora pertenece al jugador
            assert data["selected_card"]["discarded"] == False  # Ya no está descartada