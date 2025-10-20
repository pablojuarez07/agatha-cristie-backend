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

        # Orden de db.query en play_another_victim + _discard_event_card + broadcasts
        q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card                     # 1) Card.first
        q_sets = MagicMock(); q_sets.filter.return_value.all.return_value = [mock_set_1, mock_set_2]       # 2) Sets.all
        q_sc_1 = MagicMock(); q_sc_1.filter.return_value.all.return_value = [sc11, sc12, sc13]             # 3) SetCards.all
        q_cards_1 = MagicMock(); q_cards_1.filter.return_value.all.return_value = [c11, c12, c13]          # 4) Card.all
        q_owner_1 = MagicMock(); q_owner_1.filter.return_value.first.return_value = owner_2                # 5) Player.first
        q_sc_2 = MagicMock(); q_sc_2.filter.return_value.all.return_value = [sc21, sc22, sc23]             # 6) SetCards.all
        q_cards_2 = MagicMock(); q_cards_2.filter.return_value.all.return_value = [c21, c22, c23]          # 7) Card.all
        q_owner_2 = MagicMock(); q_owner_2.filter.return_value.first.return_value = owner_3                # 8) Player.first
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game                     # 9) Game.first

        # Consultas nuevas por _discard_event_card
        q_maxpos = MagicMock()
        q_maxpos.filter.return_value.order_by.return_value.first.return_value = None                        # 10) Deck.position_discard.max -> None
        q_ev_by_id = MagicMock()
        q_ev_by_id.filter.return_value.first.return_value = mock_card                                       # 11) Card.first (evento por id)
        q_deck_ev = MagicMock()
        q_deck_ev.filter.return_value.order_by.return_value.first.return_value = None                       # 12) Deck.first para la carta evento

        # Consultas para armar payload de "jugador_descarta"
        q_discarded = MagicMock()
        q_discarded.join.return_value.filter.return_value.order_by.return_value.all.return_value = []       # 13) discarded join Deck
        q_actor_hand = MagicMock()
        q_actor_hand.filter.return_value.all.return_value = []                                              # 14) actor hand

        mock_db.query.side_effect = [
            q_card, q_sets, q_sc_1, q_cards_1, q_owner_1, q_sc_2, q_cards_2, q_owner_2, q_game,
            q_maxpos, q_ev_by_id, q_deck_ev, q_discarded, q_actor_hand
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
        assert mock_broadcast.await_count == 2  # 'jugador_descarta' y 'elegir_set'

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
        # Payloads para el armado de 'sets' en el WS 'set_robado'
        sc1 = MagicMock(card_id=301); sc2 = MagicMock(card_id=302)
        cards_in_set = []  # no importa el contenido para este test
        p2 = MagicMock(player_id=2, name="Jugador 2"); p3 = MagicMock(player_id=3, name="Jugador 3")

        # Orden actual de db.query en choose_set_event_logic:
        # 1) Sets.first (set elegido)
        q_sets_first = MagicMock(); q_sets_first.filter.return_value.first.return_value = mock_set
        # 2) Sets.all (todos los sets del game)
        q_all_sets = MagicMock(); q_all_sets.filter.return_value.all.return_value = [mock_set]
        # 3) SetCards.all (cartas del set para el payload de 'set_robado')
        q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1, sc2]
        # 4) Card.all (cartas del set; puede ser vacío para el test)
        q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = cards_in_set
        # 5) Game.first (para event_active)
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
        # 6) Player.all (para action elegir_jugador_set)
        q_players = MagicMock(); q_players.filter.return_value.all.return_value = [p2, p3]

        mock_db.query.side_effect = [q_sets_first, q_all_sets, q_setcards, q_cards, q_game, q_players]

        with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
             patch('app.crud.jsonable_encoder', return_value={"mock": "data"}):
            result = await choose_set_event_logic(choose_data, mock_db)

        assert result["event_executed"] == "another_victim"
        assert "Set de Lady Eileen Brent robado - Elige objetivo" in result["message"]
        assert result["game_id"] == 1 and result["player_id"] == 1  # ya no se retorna card_id
        assert mock_set.player_id == 1 and mock_set.status == "complete"
        assert mock_game.event_active == "Lady Eileen Brent"
        mock_db.commit.assert_called_once()
        assert mock_broadcast.await_count == 2  # 'set_robado' + 'elegir_jugador_set'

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