# tests/test_play_another_victim.py

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from app.crud import *

@pytest.fixture
def mock_db():
    db = MagicMock()
    db.commit = MagicMock()
    db.rollback = MagicMock()
    db.add = MagicMock()
    db.add_all = MagicMock()
    db.flush = MagicMock()
    return db

class TestPlayAnotherVictim:
    """Test suite para play_another_victim"""

    @pytest.mark.asyncio
    async def test_play_another_victim_success_with_sets_available(self, mock_db):
        """Test exitoso cuando hay sets disponibles para robar"""
        # Mocks base
        mock_card = MagicMock(card_id=201, player_id=1, game_id=1, discarded=False, description="18")
        mock_game = MagicMock(game_id=1, event_active=None)

        mock_set_1 = MagicMock(set_id=101, player_id=2, game_id=1, status="played", detective_type="7")
        mock_set_2 = MagicMock(set_id=102, player_id=3, game_id=1, status="played", detective_type="8")

        # set 1: setcards + cards + owner
        sc11 = MagicMock(card_id=301); sc12 = MagicMock(card_id=302); sc13 = MagicMock(card_id=303)
        c11 = MagicMock(card_id=301, description="7"); c12 = MagicMock(card_id=302, description="7"); c13 = MagicMock(card_id=303, description="7")
        owner_2 = MagicMock(player_id=2, name="Jugador 2")
        # set 2: setcards + cards + owner
        sc21 = MagicMock(card_id=304); sc22 = MagicMock(card_id=305); sc23 = MagicMock(card_id=306)
        c21 = MagicMock(card_id=304, description="8"); c22 = MagicMock(card_id=305, description="8"); c23 = MagicMock(card_id=306, description="8")
        owner_3 = MagicMock(player_id=3, name="Jugador 3")

        # query mocks en el orden en que se invoca db.query en play_another_victim
        # 1) Card -> first()
        q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
        # 2) Sets -> all()
        q_sets = MagicMock(); q_sets.filter.return_value.all.return_value = [mock_set_1, mock_set_2]
        # 3) SetCards (set 1) -> all()
        q_sc_1 = MagicMock(); q_sc_1.filter.return_value.all.return_value = [sc11, sc12, sc13]
        # 4) Card (set 1) -> all()
        q_cards_1 = MagicMock(); q_cards_1.filter.return_value.all.return_value = [c11, c12, c13]
        # 5) Player (owner set 1) -> first()
        q_owner_1 = MagicMock(); q_owner_1.filter.return_value.first.return_value = owner_2
        # 6) SetCards (set 2) -> all()
        q_sc_2 = MagicMock(); q_sc_2.filter.return_value.all.return_value = [sc21, sc22, sc23]
        # 7) Card (set 2) -> all()
        q_cards_2 = MagicMock(); q_cards_2.filter.return_value.all.return_value = [c21, c22, c23]
        # 8) Player (owner set 2) -> first()
        q_owner_2 = MagicMock(); q_owner_2.filter.return_value.first.return_value = owner_3
        # 9) Game -> first()
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game

        mock_db.query.side_effect = [
            q_card,      # 1
            q_sets,      # 2
            q_sc_1,      # 3
            q_cards_1,   # 4
            q_owner_1,   # 5
            q_sc_2,      # 6
            q_cards_2,   # 7
            q_owner_2,   # 8
            q_game       # 9
        ]

        with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast:
            result = await play_another_victim(1, 1, 201, mock_db)

        assert result["event_name"] == "another_victim"
        assert result["message"] == "Elige un set para robar"
        assert result["additional_data"]["game_id"] == 1
        assert result["additional_data"]["player_id"] == 1
        assert result["additional_data"]["action_type"] == "choose_set"
        assert mock_game.event_active == "Another Victim"
        assert mock_db.commit.called
        mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_another_victim_no_sets_available(self, mock_db):
        """Test cuando no hay sets disponibles para robar (sin actualizar event_active)"""
        mock_card = MagicMock(card_id=201, player_id=1, game_id=1, discarded=False, description="18")

        # 1) Card -> first()
        q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
        # 2) Sets -> all() vacío
        q_sets = MagicMock(); q_sets.filter.return_value.all.return_value = []

        mock_db.query.side_effect = [q_card, q_sets]

        with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast:
            result = await play_another_victim(1, 1, 201, mock_db)

        assert result["event_name"] == "another_victim"
        assert result["message"] == "No hay sets disponibles para robar"
        assert result["additional_data"] == {}
        # No se hace commit ni broadcast en esta rama
        mock_db.commit.assert_not_called()
        mock_broadcast.assert_not_called()

    @pytest.mark.asyncio
    async def test_play_another_victim_card_not_found(self, mock_db):
        """Test cuando la carta no existe"""
        q_card = MagicMock(); q_card.filter.return_value.first.return_value = None
        mock_db.query.side_effect = [q_card]

        with pytest.raises(HTTPException) as exc_info:
            await play_another_victim(1, 1, 999, mock_db)

        assert exc_info.value.status_code == 500
        assert "Carta no encontrada" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_play_another_victim_database_error(self, mock_db):
        """Test cuando ocurre error en la consulta de Sets"""
        mock_card = MagicMock(card_id=201, player_id=1, game_id=1, discarded=False, description="18")

        q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
        q_sets = MagicMock(); q_sets.filter.return_value.all.side_effect = Exception("Error de base de datos")
        mock_db.query.side_effect = [q_card, q_sets]

        with pytest.raises(HTTPException) as exc_info:
            await play_another_victim(1, 1, 201, mock_db)

        assert exc_info.value.status_code == 500
        assert "Error en Another Victim" in str(exc_info.value.detail)
        mock_db.rollback.assert_called_once()

class TestChooseSetEventLogic:
    """Test suite para choose_set_event_logic"""

    @pytest.mark.asyncio
    async def test_choose_set_event_success_elegir_jugador(self, mock_db):
        """El set 11 (Lady Eileen Brent) requiere elegir jugador"""
        choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 201}

        mock_set = MagicMock(set_id=101, player_id=2, game_id=1, status="played", detective_type="11")
        mock_game = MagicMock(game_id=1, event_active="Another Victim")
        sc1 = MagicMock(card_id=301); sc2 = MagicMock(card_id=302)
        c1 = MagicMock(card_id=301, description="11"); c2 = MagicMock(card_id=302, description="11")
        p2 = MagicMock(player_id=2, name="Jugador 2"); p3 = MagicMock(player_id=3, name="Jugador 3")

        # Orden real de db.query en choose_set_event_logic:
        # 1) Sets.first, 2) SetCards.all, 3) Card.all, 4) Game.first, 5) Player.all
        q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = mock_set
        q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1, sc2]
        q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [c1, c2]
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
        q_players = MagicMock(); q_players.filter.return_value.all.return_value = [p2, p3]

        mock_db.query.side_effect = [q_sets, q_setcards, q_cards, q_game, q_players]

        with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
             patch('app.crud.jsonable_encoder', return_value={"mock": "data"}):
            result = await choose_set_event_logic(choose_data, mock_db)

        assert result["event_executed"] == "another_victim"
        assert "Set de Lady Eileen Brent robado - Elige objetivo" in result["message"]
        assert result["game_id"] == 1 and result["player_id"] == 1 and result["card_id"] == 201
        assert mock_set.player_id == 1 and mock_set.status == "complete"
        assert mock_game.event_active == "Lady Eileen Brent"
        mock_db.commit.assert_called_once()
        mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_choose_set_event_set_not_found(self, mock_db):
        """Cuando el set no existe o no cumple filtros (otro jugador, played)"""
        choose_data = {"player_id": 1, "game_id": 1, "set_id": 999, "card_id": 201}
        q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = None
        mock_db.query.side_effect = [q_sets]

        with pytest.raises(HTTPException) as exc_info:
            await choose_set_event_logic(choose_data, mock_db)

        assert exc_info.value.status_code == 404
        assert "Set no encontrado o no disponible" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_choose_set_event_set_belongs_to_current_player(self, mock_db):
        """Si pertenece al jugador actual, la query no debe devolverlo"""
        choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 201}
        q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = None
        mock_db.query.side_effect = [q_sets]

        with pytest.raises(HTTPException) as exc_info:
            await choose_set_event_logic(choose_data, mock_db)

        assert exc_info.value.status_code == 404
        assert "Set no encontrado o no disponible" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_choose_set_event_set_not_played(self, mock_db):
        """Si no está en estado played, la query no debe devolverlo"""
        choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 201}
        q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = None
        mock_db.query.side_effect = [q_sets]

        with pytest.raises(HTTPException) as exc_info:
            await choose_set_event_logic(choose_data, mock_db)

        assert exc_info.value.status_code == 404
        assert "Set no encontrado o no disponible" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_choose_set_event_database_error(self, mock_db):
        """Error genérico en base de datos"""
        choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 201}
        q_sets = MagicMock(); q_sets.filter.return_value.first.side_effect = Exception("Error de base de datos")
        mock_db.query.side_effect = [q_sets]

        with pytest.raises(HTTPException) as exc_info:
            await choose_set_event_logic(choose_data, mock_db)

        assert exc_info.value.status_code == 500
        assert "Error al elegir set" in str(exc_info.value.detail)
        mock_db.rollback.assert_called_once()