# tests/test_process_card_selection.py

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from app.crud import process_card_selection_logic
from app.schemas import CardBase

@pytest.fixture
def mock_db():
    return MagicMock()

@pytest.fixture
def sample_selection_data():
    """Datos de ejemplo para selección de carta"""
    return {
        "player_id": 1,
        "game_id": 1,
        "event_card_id": 1,
        "selected_card_id": 1,
        "event_name": "look_into_ashes",
        "available_cards": [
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
    }

class TestProcessCardSelectionLogic:
    """Test suite para process_card_selection_logic"""

    @pytest.mark.asyncio
    async def test_process_card_selection_success(self, mock_db, sample_selection_data):
        sample_selection_data["event_card_id"] = sample_selection_data["available_cards"][0]["card_id"]
        """Test exitoso de procesamiento de selección"""
        mock_result = {
            "message": "Carta seleccionada exitosamente",
            "game_id": 1,
            "event_card_id": 1,
            "player_id": 1,
            "selected_card": CardBase(**sample_selection_data["available_cards"][0]),
            "remaining_hand": [],
            "discarded_cards": []
        }

        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.select_card_from_available = AsyncMock(return_value=mock_result)
            mock_service_class.return_value = mock_service

            result = await process_card_selection_logic(sample_selection_data, mock_db)

        # Verificaciones
        assert result == mock_result
        mock_service.select_card_from_available.assert_called_once_with(
            game_id=1,
            player_id=1,
            selected_card_id=1,
            available_cards=[CardBase(**card) for card in sample_selection_data["available_cards"]],
            event_name="look_into_ashes"
        )

    @pytest.mark.asyncio
    async def test_process_card_selection_with_cardbase_objects(self, mock_db):
        """Test cuando available_cards ya son objetos CardBase"""
        selection_data = {
            "player_id": 1,
            "game_id": 1,
            "selected_card_id": 1,
            "event_card_id": 1,
            "event_name": "look_into_ashes",
            "available_cards": [
                CardBase(
                    card_id=1,
                    game_id=1,
                    player_id=None,
                    card_type="detective",
                    description="7",
                    discarded=True
                )
            ]
        }

        mock_result = {
            "message": "Carta seleccionada exitosamente",
            "game_id": 1,
            "player_id": 1,
            "selected_card": selection_data["available_cards"][0],
            "remaining_hand": [],
            "discarded_cards": []
        }

        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.select_card_from_available = AsyncMock(return_value=mock_result)
            mock_service_class.return_value = mock_service

            result = await process_card_selection_logic(selection_data, mock_db)

        assert result == mock_result

    @pytest.mark.asyncio
    async def test_process_card_selection_http_exception(self, mock_db, sample_selection_data):
        """Test cuando se lanza HTTPException"""
        sample_selection_data["event_card_id"] = sample_selection_data["available_cards"][0]["card_id"]
        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.select_card_from_available = AsyncMock(
                side_effect=HTTPException(status_code=400, detail="Carta no disponible")
            )
            mock_service_class.return_value = mock_service

            with pytest.raises(HTTPException) as exc_info:
                await process_card_selection_logic(sample_selection_data, mock_db)

            assert exc_info.value.status_code == 400
            assert "Carta no disponible" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_process_card_selection_generic_exception(self, mock_db, sample_selection_data):
        """Test cuando ocurre una excepción genérica"""
        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.select_card_from_available = AsyncMock(
                side_effect=Exception("Error de base de datos")
            )
            mock_service_class.return_value = mock_service

            with pytest.raises(HTTPException) as exc_info:
                await process_card_selection_logic(sample_selection_data, mock_db)

            assert exc_info.value.status_code == 500
            assert "Error al seleccionar carta" in str(exc_info.value.detail)
            mock_db.rollback.assert_called_once()

    @pytest.mark.asyncio
    async def test_process_card_selection_default_event_name(self, mock_db):
        """Test con event_name por defecto"""
        selection_data = {
            "player_id": 1,
            "game_id": 1,
            "event_card_id": 1,
            "selected_card_id": 1,
            "available_cards": []
        }

        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.select_card_from_available = AsyncMock(return_value={})
            mock_service_class.return_value = mock_service

            await process_card_selection_logic(selection_data, mock_db)

            # Verificar que se usa el event_name por defecto
            mock_service.select_card_from_available.assert_called_once()
            call_kwargs = mock_service.select_card_from_available.call_args[1]
            assert call_kwargs["event_name"] == "card_selection"