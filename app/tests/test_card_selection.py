# tests/test_card_selection.py

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException, status
from app.game.card_selection import CardSelectionService
from app.models import Card, Deck, Player
from app.schemas import CardBase

@pytest.fixture
def mock_db():
    return MagicMock()

@pytest.fixture
def card_selection_service(mock_db):
    return CardSelectionService(mock_db)

@pytest.fixture
def sample_cards():
    """Cartas de ejemplo para testing"""
    return [
        CardBase(
            card_id=1,
            game_id=1,
            player_id=None,
            card_type="detective",
            description="7",
            discarded=True
        ),
        CardBase(
            card_id=2,
            game_id=1,
            player_id=None,
            card_type="event",
            description="23",
            discarded=True
        ),
        CardBase(
            card_id=3,
            game_id=1,
            player_id=None,
            card_type="not_so_fast",
            description="16",
            discarded=True
        )
    ]

@pytest.fixture
def sample_db_cards():
    """Cartas de la base de datos para testing"""
    return [
        MagicMock(
            card_id=1,
            game_id=1,
            player_id=None,
            card_type="detective",
            description="7",
            discarded=True
        ),
        MagicMock(
            card_id=2,
            game_id=1,
            player_id=None,
            card_type="event",
            description="23",
            discarded=True
        )
    ]

class TestCardSelectionService:
    """Test suite para CardSelectionService"""

    @pytest.mark.asyncio
    async def test_get_available_cards_from_discard_success(self, card_selection_service, mock_db, sample_db_cards):
        """Test exitoso para obtener cartas del descarte"""
        # Configurar mock
        mock_query = MagicMock()
        mock_query.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = sample_db_cards
        mock_db.query.return_value = mock_query

        result = await card_selection_service.get_available_cards_from_discard(1, 5)

        # Verificaciones
        assert len(result) == 2
        assert all(isinstance(card, CardBase) for card in result)
        assert result[0].card_id == 1
        assert result[1].card_id == 2
        
        # Verificar que se llamó con orden descendente (últimas cartas primero)
        mock_query.join.return_value.filter.return_value.order_by.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_available_cards_from_discard_empty(self, card_selection_service, mock_db):
        """Test cuando no hay cartas en el descarte"""
        mock_query = MagicMock()
        mock_query.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []
        mock_db.query.return_value = mock_query

        result = await card_selection_service.get_available_cards_from_discard(1, 5)

        assert result == []

    @pytest.mark.asyncio
    async def test_validate_card_selection_success(self, card_selection_service, mock_db, sample_cards):
        """Test exitoso de validación de selección"""
        # Mock de jugador existente
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_db.query.return_value.filter.return_value.first.return_value = mock_player

        # Mock de carta existente
        mock_card = MagicMock()
        mock_card.card_id = 1
        mock_db.query.return_value.filter.return_value.first.return_value = mock_card

        result = await card_selection_service.validate_card_selection(1, 1, 1, sample_cards)

        assert result == mock_card

    @pytest.mark.asyncio
    async def test_validate_card_selection_player_not_found(self, card_selection_service, mock_db, sample_cards):
        """Test cuando el jugador no existe"""
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            await card_selection_service.validate_card_selection(1, 999, 1, sample_cards)

        assert exc_info.value.status_code == 404
        assert "Jugador no encontrado" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_validate_card_selection_card_not_available(self, card_selection_service, mock_db, sample_cards):
        """Test cuando la carta seleccionada no está disponible"""
        mock_player = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = mock_player

        # Intentar seleccionar carta que no está en available_cards
        with pytest.raises(HTTPException) as exc_info:
            await card_selection_service.validate_card_selection(1, 1, 999, sample_cards)

        assert exc_info.value.status_code == 400
        assert "La carta seleccionada no está disponible" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_select_card_from_available_success(self, card_selection_service, mock_db, sample_cards):
        """Test exitoso de selección de carta"""
        # Mock de validación
        mock_card = MagicMock()
        mock_card.card_id = 1
        mock_card.player_id = None
        mock_card.discarded = True
        mock_card.game_id = 1
        mock_card.card_type = "detective"
        mock_card.description = "7"

        with patch.object(card_selection_service, 'validate_card_selection', AsyncMock(return_value=mock_card)):
            # Mock de fila en Deck
            mock_deck_row = MagicMock()
            mock_deck_row.discarded = True
            mock_db.query.return_value.filter.return_value.first.return_value = mock_deck_row

            # Mock de jugador
            mock_player = MagicMock()
            mock_player.name = "Jugador1"
            mock_db.query.return_value.get.return_value = mock_player

            # Mock de mano actualizada
            with patch.object(card_selection_service, '_get_player_hand', AsyncMock(return_value=[])):
                with patch.object(card_selection_service, 'get_available_cards_from_discard', AsyncMock(return_value=[])):
                    with patch("app.game.card_selection.manager.broadcast", new_callable=AsyncMock) as mock_broadcast:
                        result = await card_selection_service.select_card_from_available(
                            game_id=1,
                            player_id=1,
                            selected_card_id=1,
                            available_cards=sample_cards,
                            event_name="test_event"
                        )

        # Verificaciones
        assert result["message"] == "Carta seleccionada exitosamente en test_event"
        assert result["game_id"] == 1
        assert result["player_id"] == 1
        assert result["selected_card"]["card_id"] == 1
        
        # Verificar que se actualizó la carta
        assert mock_card.player_id == 1
        assert mock_card.discarded == False
        
        # Verificar que se actualizó el deck
        assert mock_deck_row.discarded == False
        assert mock_deck_row.position_discard is None
        assert mock_deck_row.taken == True
        
        # Verificar commit y broadcast
        assert mock_db.commit.call_count == 2
        mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_prepare_card_selection_success(self, card_selection_service, mock_db):
        """Test exitoso de preparación de selección"""
        sample_cards = [
            CardBase(card_id=1, game_id=1, player_id=None, card_type="detective", description="7", discarded=True),
            CardBase(card_id=2, game_id=1, player_id=None, card_type="event", description="23", discarded=True)
        ]

        with patch.object(card_selection_service, 'get_available_cards_from_discard', AsyncMock(return_value=sample_cards)):
            with patch("app.game.card_selection.manager.broadcast", new_callable=AsyncMock) as mock_broadcast:
                result = await card_selection_service.prepare_card_selection(
                    game_id=1,
                    player_id=1,
                    event_name="look_into_ashes",
                    limit=5
                )

        # Verificaciones
        assert result["available_cards"] == [card.dict() for card in sample_cards]
        assert result["action_required"] == True
        assert result["action_type"] == "select_discarded_card"
        assert result["event_name"] == "look_into_ashes"
        
        # Verificar broadcast
        mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_prepare_card_selection_no_cards_available(self, card_selection_service, mock_db):
        """Test cuando no hay cartas disponibles para selección"""
        with patch.object(card_selection_service, 'get_available_cards_from_discard', AsyncMock(return_value=[])):
            with pytest.raises(HTTPException) as exc_info:
                await card_selection_service.prepare_card_selection(1, 1, "test_event")

        assert exc_info.value.status_code == 400
        assert "No hay cartas disponibles para seleccionar" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_get_player_hand(self, card_selection_service, mock_db):
        """Test para obtener mano del jugador"""
        mock_cards = [
            MagicMock(
                card_id=1,
                game_id=1,
                player_id=1,
                card_type="detective",
                description="7",
                discarded=False
            ),
            MagicMock(
                card_id=2,
                game_id=1,
                player_id=1,
                card_type="event",
                description="23",
                discarded=False
            )
        ]
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        result = await card_selection_service._get_player_hand(1, 1)

        assert len(result) == 2
        assert all(isinstance(card, CardBase) for card in result)
        assert result[0].card_id == 1
        assert result[1].card_id == 2