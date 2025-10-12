# tests/test_play_look_into_ashes.py

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from app.crud import play_look_into_ashes

@pytest.fixture
def mock_db():
    return MagicMock()

class TestPlayLookIntoAshes:
    """Test suite para play_look_into_ashes"""

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_success(self, mock_db):
        """Test exitoso de play_look_into_ashes"""
        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False
        mock_card.description = "20"  # Look Into Ashes

        # Mock de posición de descarte
        mock_max_pos = MagicMock()
        mock_max_pos.__getitem__.return_value = 5
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

        # Mock de fila en Deck
        mock_deck_row = MagicMock()
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_card
        mock_db.query.return_value.filter.return_value.first.return_value = mock_deck_row

        # Mock del servicio de selección
        selection_data = {
            "available_cards": [{"card_id": 1, "description": "7"}],
            "action_required": True,
            "action_type": "select_discarded_card",
            "event_name": "look_into_ashes"
        }

        with patch("app.crud.CardSelectionService") as mock_service_class, \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast:
            
            mock_service = MagicMock()
            mock_service.prepare_card_selection = AsyncMock(return_value=selection_data)
            mock_service_class.return_value = mock_service

            result = await play_look_into_ashes(1, 1, 101, mock_db)

        # Verificaciones
        assert result["event_name"] == "look_into_ashes"
        assert result["message"] == "Selecciona una carta del mazo de descarte"
        assert result["additional_data"] == selection_data
        
        # Verificar que la carta fue descartada
        assert mock_card.discarded == True
        assert mock_card.player_id is None
        
        # Verificar que se actualizó el deck
        assert mock_deck_row.discarded == True
        assert mock_deck_row.position_discard == 6  # 5 + 1
        
        # Verificar commit
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_card_not_found(self, mock_db):
        """Test cuando la carta no existe"""
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await play_look_into_ashes(1, 1, 999, mock_db)

        assert exc_info.value.status_code == 404
        assert "Carta no encontrada" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_card_already_discarded(self, mock_db):
        """Test cuando la carta ya está descartada"""
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = True  # Ya descartada

        mock_db.query.return_value.filter.return_value.first.return_value = mock_card

        with pytest.raises(HTTPException) as exc_info:
            await play_look_into_ashes(1, 1, 101, mock_db)

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_card_belongs_to_other_player(self, mock_db):
        """Test cuando la carta pertenece a otro jugador"""
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 2  # Pertenece a otro jugador
        mock_card.game_id = 1
        mock_card.discarded = False

        mock_db.query.return_value.filter.return_value.first.return_value = mock_card

        with pytest.raises(HTTPException) as exc_info:
            await play_look_into_ashes(1, 1, 101, mock_db)

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_no_discarded_cards(self, mock_db):
        """Test cuando no hay cartas en el descarte"""
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False

        mock_db.query.return_value.filter.return_value.first.return_value = mock_card

        # Mock de posición de descarte
        mock_max_pos = MagicMock()
        mock_max_pos.__getitem__.return_value = 5
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

        # Mock de fila en Deck
        mock_deck_row = MagicMock()
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_card
        mock_db.query.return_value.filter.return_value.first.return_value = mock_deck_row

        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.prepare_card_selection = AsyncMock(
                side_effect=HTTPException(status_code=400, detail="No hay cartas disponibles para seleccionar")
            )
            mock_service_class.return_value = mock_service

            with pytest.raises(HTTPException) as exc_info:
                await play_look_into_ashes(1, 1, 101, mock_db)

            assert exc_info.value.status_code == 400
            assert "No hay cartas disponibles" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_database_error(self, mock_db):
        """Test cuando ocurre error en la base de datos"""
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False

        mock_db.query.return_value.filter.return_value.first.return_value = mock_card
        mock_db.commit.side_effect = Exception("Error de base de datos")

        with patch("app.crud.CardSelectionService") as mock_service_class:
            mock_service = MagicMock()
            mock_service.prepare_card_selection = AsyncMock(return_value={})
            mock_service_class.return_value = mock_service

            with pytest.raises(HTTPException) as exc_info:
                await play_look_into_ashes(1, 1, 101, mock_db)

            assert exc_info.value.status_code == 500
            assert "Error en Look Into Ashes" in str(exc_info.value.detail)
            mock_db.rollback.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_look_into_ashes_create_new_deck_entry(self, mock_db):
        """Test cuando se crea nueva entrada en Deck"""
        mock_card = MagicMock()
        mock_card.card_id = 101
        mock_card.player_id = 1
        mock_card.game_id = 1
        mock_card.discarded = False

        mock_db.query.return_value.filter.return_value.first.return_value = mock_card

        # Mock de posición de descarte
        mock_max_pos = MagicMock()
        mock_max_pos.__getitem__.return_value = 5
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

        # Simular que no existe fila en Deck (retornar None)
        mock_db.query.return_value.filter.return_value.order_by.return_value.first.return_value = None

        with patch("app.crud.CardSelectionService") as mock_service_class, \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock):
            
            mock_service = MagicMock()
            mock_service.prepare_card_selection = AsyncMock(return_value={})
            mock_service_class.return_value = mock_service

            await play_look_into_ashes(1, 1, 101, mock_db)

            # Verificar que se agregó nueva entrada a Deck
            mock_db.add.assert_called_once()