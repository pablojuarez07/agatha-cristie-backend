# test_detective_sets.py
import pytest
import asyncio
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, AsyncMock, patch
from main import app
from app.schemas import PlayCardRequest, ChoosePlayerRequest, ChooseSecretRequest
from app.database import get_db
from fastapi import HTTPException, status
from app.models import Sets, Card, Player, Secret, SetCards

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

class TestDetectiveSetsEndpoints:
    """Tests para los endpoints de sets de detectives"""

    def test_jugar_set_detectives_exitoso(self, client):
        """Test jugar set de detectives exitosamente"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[101, 102, 103])
        
        mock_response = {
            "message": "Set de Hercule Poirot creado - Elige objetivo",
            "event_executed": "detective_set_created",
            "game_id": 1,
            "player_id": 1,
            "additional_data": {
                "set_id": 1,
                "detective_type": "Hercule Poirot",
                "action_type": "choose_secret",
                "set_cards": [
                    {"card_id": 101, "description": "7", "card_type": "detective"},
                    {"card_id": 102, "description": "7", "card_type": "detective"},
                    {"card_id": 103, "description": "7", "card_type": "detective"}
                ]
            }
        }

        with patch("app.api.rest.endpoints.play_card_logic", return_value=mock_response) as mock_logic:
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 200
            mock_logic.assert_called_once()
            
            data = response.json()
            assert "Set de Hercule Poirot creado" in data["message"]
            assert data["event_executed"] == "detective_set_created"
            assert data["additional_data"]["detective_type"] == "Hercule Poirot"

    def test_elegir_jugador_detectives_exitoso(self, client):
        """Test elegir jugador para set de detectives"""
        choose_data = ChoosePlayerRequest(
            player_id=1, 
            game_id=1, 
            set_id=1, 
            target_player_id=2
        )
        
        mock_response = {
            "message": "Jugador objetivo seleccionado: debe elegir qué secreto revelar",
            "event_executed": "detective_choose_player",
            "game_id": 1,
            "player_id": 1,
            "additional_data": {
                "set_id": 1,
                "owner_player_id": 1,
                "target_player_id": 2,
                "action_type": "choose_secret",
                "using_target_choice": True
            }
        }

        with patch("app.api.rest.endpoints.choose_player_logic", return_value=mock_response) as mock_logic:
            response = client.put("/elegir_jugador_detectives", json=choose_data.model_dump())
            assert response.status_code == 200
            mock_logic.assert_called_once()
            
            data = response.json()
            assert "Jugador objetivo seleccionado" in data["message"]
            assert data["additional_data"]["target_player_id"] == 2

    def test_elegir_secreto_detectives_exitoso(self, client):
        """Test elegir secreto para set de detectives"""
        choose_data = ChooseSecretRequest(
            player_id=1, 
            game_id=1, 
            set_id=1, 
            secret_id=50
        )
        
        mock_response = {
            "message": "Secreto revelado exitosamente",
            "event_executed": "hercule_poirot_reveal_secret",
            "game_id": 1,
            "player_id": 1,
            "additional_data": {
                "set_id": 1,
                "secret_id": 50
            }
        }

        with patch("app.api.rest.endpoints.choose_secret_logic", return_value=mock_response) as mock_logic:
            response = client.put("/elegir_secreto_detectives", json=choose_data.model_dump())
            assert response.status_code == 200
            mock_logic.assert_called_once()
            
            data = response.json()
            assert data["event_executed"] == "hercule_poirot_reveal_secret"

class TestDetectiveSetsLogic:
    """Tests unitarios de la lógica de sets de detectives"""
    
    @pytest.fixture
    def mock_game_data(self):
        """Fixture con datos mock de juego"""
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.game_id = 1
        
        return mock_game, mock_player

    @pytest.mark.asyncio
    async def test_create_detective_set_hercule_poirot(self):
        """Test crear set de Hercule Poirot exitosamente"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102, 103]  # 3 cartas de Hercule Poirot (desc "7")

        mock_db = MagicMock()
        
        # Mock de cartas válidas
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="7", card_type="detective"),
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="7", card_type="detective"),
            MagicMock(card_id=103, player_id=1, game_id=1, discarded=False, description="7", card_type="detective")
        ]
        
        # Mock de partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        # Primer .all() => cartas del set; Segundo .all() => cartas restantes en mano
        mock_remaining_cards = [
            MagicMock(card_id=104, card_type="event", description="17", discarded=False)
        ]
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            mock_cards,          # cards del set
            mock_remaining_cards # remaining_hand
        ]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game

        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
            # Verificaciones
            assert "Set de Hercule Poirot creado" in result["message"]
            assert result["event_executed"] == "detective_set_created"
            assert result["additional_data"]["detective_type"] == "Hercule Poirot"
            assert result["additional_data"]["action_type"] == "choose_secret"
            assert mock_db.commit.called

    @pytest.mark.asyncio
    async def test_create_detective_set_con_comodin(self):
        """Test crear set de detectives usando carta comodín Harley Quin"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        # Debe cumplir la cantidad requerida (3): 2 Miss Marple + 1 comodín
        card_ids = [101, 102, 103]

        mock_db = MagicMock()
        
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="8", card_type="detective"),
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="8", card_type="detective"),
            MagicMock(card_id=103, player_id=1, game_id=1, discarded=False, description="14", card_type="detective")
        ]
        
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        # Primer .all() => cartas del set; Segundo .all() => cartas restantes
        mock_remaining_cards = [
            MagicMock(card_id=201, card_type="event", description="17", discarded=False)
        ]
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            mock_cards,
            mock_remaining_cards
        ]
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game

        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
            assert "Set de Miss Marple creado" in result["message"]
            assert result["additional_data"]["detective_type"] == "Miss Marple"

    @pytest.mark.asyncio
    async def test_create_detective_set_cartas_invalidas(self):
        """Test crear set con cartas que no pertenecen al jugador"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102, 103]

        mock_db = MagicMock()
        
        # Simular que el filtro de la DB retorna menos cartas que las pedidas (len mismatch)
        # Primer .all() => solo 2 cartas válidas (dispara 400)
        mock_cards_filtered = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="7"),
            MagicMock(card_id=103, player_id=1, game_id=1, discarded=False, description="7")
        ]
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            mock_cards_filtered
        ]

        with pytest.raises(HTTPException) as exc_info:
            await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "Algunas cartas no son válidas" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_create_detective_set_detectives_diferentes(self):
        """Test crear set con cartas de detectives diferentes (sin comodín)"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102, 103]  # Diferentes detectives

        mock_db = MagicMock()
        
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="7"),  # Hercule Poirot
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="8"),  # Miss Marple
            MagicMock(card_id=103, player_id=1, game_id=1, discarded=False, description="10")  # Parker Pyne
        ]
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        with pytest.raises(HTTPException) as exc_info:
            await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "Las cartas del set deben ser del mismo detective" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_create_detective_set_cantidad_incorrecta(self):
        """Test crear set con cantidad incorrecta de cartas"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102]  # Solo 2 cartas para Hercule Poirot (necesita 3)

        mock_db = MagicMock()
        
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="7"),
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="7")
        ]
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        with pytest.raises(HTTPException) as exc_info:
            await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "Se necesitan 3 cartas" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_choose_player_logic_exitoso(self):
        """Test choose_player_logic exitoso"""
        from app.crud import choose_player_logic

        choose_data = {
            "set_id": 1,
            "player_id": 1,
            "game_id": 1,
            "target_player_id": 2
        }

        mock_db = MagicMock()
        
        # Mock del set
        mock_set = MagicMock()
        mock_set.set_id = 1
        mock_set.game_id = 1
        mock_set.player_id = 1
        mock_set.status = "complete"
        mock_set.detective_type = "9"  # Mr Satterthwaite (requiere target)
        
        # Mock de cartas del set
        mock_set_cards = [
            MagicMock(card_id=101),
            MagicMock(card_id=102)
        ]
        mock_cards = [
            MagicMock(card_id=101, description="9"),
            MagicMock(card_id=102, description="9")
        ]
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_set,  # Para el set
            None,      # Para set_cards (primer call)
            mock_set_cards,  # Para set_cards (segundo call)
            mock_cards       # Para cards
        ]

        with patch("app.crud.manager.broadcast", new=AsyncMock()), \
             patch("app.crud._execute_detective_action", new=AsyncMock(return_value={
                 "event_executed": "detective_choose_player",
                 "message": "Acción ejecutada"
             })):
            
            result = await choose_player_logic(choose_data, mock_db)
            
            assert "Jugador objetivo seleccionado" in result["message"]
            assert result["additional_data"]["target_player_id"] == 2
            assert result["additional_data"]["using_target_choice"] == True

    @pytest.mark.asyncio
    async def test_choose_secret_logic_exitoso(self):
        """Test choose_secret_logic exitoso"""
        from app.crud import choose_secret_logic

        choose_data = {
            "set_id": 1,
            "player_id": 1,
            "game_id": 1,
            "secret_id": 50
        }

        mock_db = MagicMock()
        
        # Mock del set
        mock_set = MagicMock()
        mock_set.set_id = 1
        mock_set.game_id = 1
        mock_set.player_id = 1
        mock_set.status = "complete"
        mock_set.detective_type = "7"  # Hercule Poirot
        
        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 50
        mock_secret.game_id = 1
        mock_secret.description = "3"
        mock_secret.revealed = False
        
        # Mock de cartas
        mock_set_cards = [MagicMock(card_id=101), MagicMock(card_id=102)]
        mock_cards = [
            MagicMock(card_id=101, description="7"),
            MagicMock(card_id=102, description="7")
        ]
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_set,      # Set
            mock_secret,   # Secret
            mock_set_cards, # SetCards
            mock_cards     # Cards
        ]

        with patch("app.crud.manager.broadcast", new=AsyncMock()), \
             patch("app.crud._execute_detective_action", new=AsyncMock(return_value={
                 "event_executed": "hercule_poirot_reveal_secret",
                 "message": "Secreto revelado"
             })):
            
            result = await choose_secret_logic(choose_data, mock_db)
            
            assert result["event_executed"] == "hercule_poirot_reveal_secret"
            mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_choose_secret_logic_con_ariadne(self):
        """Test choose_secret_logic con Ariadne Oliver"""
        from app.crud import choose_secret_logic

        choose_data = {
            "set_id": 1,
            "player_id": 1,
            "game_id": 1,
            "secret_id": 50,
            "using_ariadne": True
        }

        mock_db = MagicMock()
        
        # Mock del set
        mock_set = MagicMock()
        mock_set.set_id = 1
        mock_set.game_id = 1
        mock_set.player_id = 1  # Dueño del set
        mock_set.status = "complete"
        
        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 50
        mock_secret.game_id = 1
        mock_secret.player_id = 1  # Pertenece al dueño del set
        mock_secret.revealed = False
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_set,
            mock_secret
        ]

        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await choose_secret_logic(choose_data, mock_db)
            
            assert "Ariadne Oliver" in result["message"]
            assert result["event_executed"] == "ariadne_oliver_reveal_secret"
            assert mock_secret.revealed == True
            mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_choose_secret_logic_target_choice(self):
        """Test choose_secret_logic con elección de objetivo"""
        from app.crud import choose_secret_logic

        choose_data = {
            "set_id": 1,
            "player_id": 2,  # Jugador objetivo
            "game_id": 1,
            "secret_id": 50,
            "using_target_choice": True,
            "target_player_id": 2
        }

        mock_db = MagicMock()
        
        # Mock del set
        mock_set = MagicMock()
        mock_set.set_id = 1
        mock_set.game_id = 1
        mock_set.player_id = 1  # Dueño diferente al jugador que elige
        mock_set.status = "complete"
        
        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 50
        mock_secret.game_id = 1
        mock_secret.player_id = 2  # Pertenece al jugador objetivo
        mock_secret.revealed = False
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_set,
            mock_secret
        ]

        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await choose_secret_logic(choose_data, mock_db)
            
            assert "Secreto revelado por el jugador objetivo" in result["message"]
            assert result["event_executed"] == "target_choose_and_reveal_secret"
            assert mock_secret.revealed == True
            assert mock_set.status == "played"
            mock_db.commit.assert_called_once()

class TestDetectiveHandlers:
    """Tests para los handlers específicos de detectives"""
    
    @pytest.mark.asyncio
    async def test_handle_hercule_poirot(self):
        """Test handler de Hercule Poirot"""
        from app.detectives.handlers import handle_hercule_poirot

        mock_set = MagicMock()
        mock_set.player_id = 1
        mock_set.game_id = 1
        
        mock_cards = [MagicMock(), MagicMock(), MagicMock()]
        
        play_data = {"secret_id": 50}
        
        mock_db = MagicMock()
        
        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 50
        mock_secret.description = "3"
        mock_secret.revealed = False
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_secret

        result = await handle_hercule_poirot(mock_set, mock_cards, play_data, mock_db)
        
        assert result["event_executed"] == "hercule_poirot_reveal_secret"
        assert mock_secret.revealed == True
        assert result["additional_data"]["secret_id"] == 50

    @pytest.mark.asyncio
    async def test_handle_miss_marple(self):
        """Test handler de Miss Marple"""
        from app.detectives.handlers import handle_miss_marple

        mock_set = MagicMock()
        mock_set.player_id = 1
        mock_set.game_id = 1
        
        mock_cards = [MagicMock(), MagicMock(), MagicMock()]
        
        play_data = {"secret_id": 50}
        
        mock_db = MagicMock()
        
        mock_secret = MagicMock()
        mock_secret.secret_id = 50
        mock_secret.description = "3"
        mock_secret.revealed = False
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_secret

        result = await handle_miss_marple(mock_set, mock_cards, play_data, mock_db)
        
        assert result["event_executed"] == "miss_marple_reveal_secret"
        assert mock_secret.revealed == True

    @pytest.mark.asyncio
    async def test_handle_parker_pyne(self):
        """Test handler de Parker Pyne"""
        from app.detectives.handlers import handle_parker_pyne

        mock_set = MagicMock()
        mock_set.player_id = 1
        mock_set.game_id = 1
        
        mock_cards = [MagicMock(), MagicMock(), MagicMock()]
        
        play_data = {"secret_id": 50}
        
        mock_db = MagicMock()
        
        mock_secret = MagicMock()
        mock_secret.secret_id = 50
        mock_secret.description = "3"
        mock_secret.revealed = True  # Ya estaba revelado
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_secret

        result = await handle_parker_pyne(mock_set, mock_cards, play_data, mock_db)
        
        assert result["event_executed"] == "parker_pyne_hide_secret"
        assert mock_secret.revealed == False  # Ahora está oculto

    @pytest.mark.asyncio
    async def test_handle_not_implemented(self):
        """Test handler para detectives no implementados"""
        from app.detectives.handlers import handle_not_implemented

        mock_set = MagicMock()
        mock_set.player_id = 1
        mock_set.game_id = 1
        mock_set.detective_type = "Tommy Beresford"
        
        mock_cards = [MagicMock(), MagicMock()]
        
        play_data = {}
        mock_db = MagicMock()

        result = await handle_not_implemented(mock_set, mock_cards, play_data, mock_db)
        
        assert "Tommy Beresford" in result["message"]
        assert "pendiente de implementación" in result["additional_data"]["note"]

class TestPlayCardLogicIntegration:
    """Tests de integración para play_card_logic con sets de detectives"""
    
    @pytest.mark.asyncio
    async def test_play_card_logic_detective_set(self):
        """Test play_card_logic con múltiples cartas (set de detectives)"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1,
            "game_id": 1,
            "card_ids": [101, 102, 103]  # Set de detectives
        }

        mock_db = MagicMock()
        
        # Mock de partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game

        with patch("app.crud._create_detective_set_logic", new=AsyncMock(return_value={
            "message": "Set creado exitosamente",
            "event_executed": "detective_set_created",
            "game_id": 1,
            "player_id": 1
        })):
            
            result = await play_card_logic(play_data, mock_db)
            
            assert result["event_executed"] == "detective_set_created"
            # Verificar que se llamó a la función de crear set
            from app.crud import _create_detective_set_logic
            _create_detective_set_logic.assert_called_once_with(1, 1, [101, 102, 103], mock_db)

    @pytest.mark.asyncio
    async def test_play_card_logic_ariadne_oliver(self):
        """Test play_card_logic con Ariadne Oliver agregada a set existente"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1,
            "game_id": 1,
            "card_ids": [150],  # Carta Ariadne Oliver
            "target_set_id": 5  # Set objetivo
        }

        mock_db = MagicMock()
        
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.turn_player_id = 1
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_game

        with patch("app.crud.add_ariadne_to_set_logic", new=AsyncMock(return_value={
            "message": "Ariadne agregada exitosamente",
            "event_executed": "ariadne_oliver",
            "game_id": 1,
            "player_id": 1
        })):
            
            result = await play_card_logic(play_data, mock_db)
            
            assert result["event_executed"] == "ariadne_oliver"
            from app.crud import add_ariadne_to_set_logic
            add_ariadne_to_set_logic.assert_called_once_with(1, 1, 150, 5, mock_db)

    @pytest.mark.asyncio
    async def test_play_card_logic_sin_card_ids(self):
        """Test play_card_logic sin card_ids"""
        from app.crud import play_card_logic

        play_data = {
            "player_id": 1,
            "game_id": 1,
            "card_ids": []  # Sin cartas
        }

        mock_db = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await play_card_logic(play_data, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "Debe proporcionar card_ids" in str(exc_info.value.detail)

class TestEdgeCases:
    """Tests para casos edge y validaciones"""
    
    @pytest.mark.asyncio
    async def test_create_set_solo_comodin(self):
        """Test crear set solo con cartas comodín (no permitido)"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102]  # Solo comodines

        mock_db = MagicMock()
        
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="14"),
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="14")
        ]
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        with pytest.raises(HTTPException) as exc_info:
            await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "comodín requiere al menos una carta de detective original" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_ariadne_en_set(self):
        """Test intentar incluir Ariadne Oliver en creación de set (no permitido)"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102, 103]  # Incluye Ariadne

        mock_db = MagicMock()
        
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="7"),
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="7"),
            MagicMock(card_id=103, player_id=1, game_id=1, discarded=False, description="15")  # Ariadne
        ]
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        with pytest.raises(HTTPException) as exc_info:
            await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "Ariadne Oliver no puede formar un set" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_detective_no_valido(self):
        """Test crear set con detective no válido"""
        from app.crud import _create_detective_set_logic

        player_id = 1
        game_id = 1
        card_ids = [101, 102]  # Detective no válido

        mock_db = MagicMock()
        
        mock_cards = [
            MagicMock(card_id=101, player_id=1, game_id=1, discarded=False, description="99"),  # No existe
            MagicMock(card_id=102, player_id=1, game_id=1, discarded=False, description="99")
        ]
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        with pytest.raises(HTTPException) as exc_info:
            await _create_detective_set_logic(player_id, game_id, card_ids, mock_db)
            
        assert exc_info.value.status_code == 400
        assert "Detective no válido" in str(exc_info.value.detail)

if __name__ == "__main__":
    pytest.main([__file__, "-v"])