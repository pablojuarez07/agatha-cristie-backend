import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, AsyncMock, patch
from main import app
from app.schemas import PlayCardRequest, ElegirSecretoEventRequest, ChoosePlayerEventRequest
from app.database import get_db
from app.models import Game, Player, Card, Secret, Deck
from fastapi import HTTPException, status

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

@pytest.fixture
def mock_db():
    return MagicMock()

@pytest.fixture
def sample_game_data():
    return {
        "game_id": 1,
        "player_id": 1,
        "target_player_id": 2,
        "secret_id": 456,
        "event_card_id": 123
    }

@pytest.fixture
def sample_revealed_secrets():
    return [
        MagicMock(
            secret_id=456,
            game_id=1,
            player_id=1,
            card_type="Secreto",
            description="6",
            revealed=True
        ),
        MagicMock(
            secret_id=789,
            game_id=1, 
            player_id=2,
            card_type="Secreto",
            description="6",
            revealed=True
        )
    ]

class TestAndThenThereWasOneMore:
    """Test suite para la carta And Then There Was One More"""

    # Tests para el endpoint /jugar_carta
    def test_jugar_and_then_there_was_one_more_exitoso(self, client):
        """Test jugar carta And Then There Was One More exitosamente"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[123])
        
        mock_response = {
            "event_executed": "and_then_there_was_one_more",
            "message": "Elige un secreto revelado para ocultar y reassignar",
            "game_id": 1,
            "player_id": 1,
            "additional_data": {
                "available_secrets": [
                    {
                        "secret_id": 456,
                        "description": "6",
                        "player_id": 1,
                        "revealed": True
                    }
                ]
            }
        }

        with patch("app.api.rest.endpoints.play_card_logic", return_value=mock_response) as mock_logic:
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 200
            
            data = response.json()
            assert data["event_executed"] == "and_then_there_was_one_more"
            assert "Elige un secreto revelado" in data["message"]
            assert "available_secrets" in data["additional_data"]
            
            mock_logic.assert_called_once()

    def test_jugar_and_then_there_was_one_more_sin_secretos_revelados(self, client):
        """Test cuando no hay secretos revelados disponibles"""
        play_data = PlayCardRequest(player_id=1, game_id=1, card_ids=[123])
        
        with patch("app.api.rest.endpoints.play_card_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=400,
                detail="No hay secretos revelados para seleccionar"
            )
            
            response = client.put("/jugar_carta", json=play_data.model_dump())
            assert response.status_code == 400
            assert "No hay secretos revelados" in response.text

    # Tests para el endpoint /elegir_secreto_evento
    def test_elegir_secreto_evento_exitoso(self, client, sample_game_data):
        """Test elegir secreto exitosamente"""
        choose_secret_data = ElegirSecretoEventRequest(
            player_id=sample_game_data["player_id"],
            game_id=sample_game_data["game_id"],
            secret_id=sample_game_data["secret_id"],
            event_card_id=sample_game_data["event_card_id"]
        )

        mock_response = {
            "message": "Secreto seleccionado, ahora elige un jugador objetivo",
            "event_executed": "and_then_there_was_one_more_choose_player",
            "game_id": 1,
            "player_id": 1,
            "secret_id": 456
        }

        with patch("app.api.rest.endpoints.robar_secreto_event_logic", return_value=mock_response) as mock_logic:
            response = client.put("/elegir_secreto_evento", json=choose_secret_data.model_dump())
            assert response.status_code == 200
            
            data = response.json()
            assert data["event_executed"] == "and_then_there_was_one_more_choose_player"
            assert "Secreto seleccionado" in data["message"]
            assert data["secret_id"] == 456
            
            mock_logic.assert_called_once()

    def test_elegir_secreto_evento_no_encontrado(self, client):
        """Test cuando el secreto no existe"""
        choose_secret_data = ElegirSecretoEventRequest(
            player_id=1,
            game_id=1,
            secret_id=999,  # Secreto que no existe
            event_card_id=123
        )

        with patch("app.api.rest.endpoints.robar_secreto_event_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404,
                detail="Secreto no encontrado o no está revelado"
            )
            
            response = client.put("/elegir_secreto_evento", json=choose_secret_data.model_dump())
            assert response.status_code == 404
            assert "Secreto no encontrado" in response.text

    # Tests para el endpoint /elegir_jugador_evento
    def test_elegir_jugador_evento_and_then_there_was_one_more(self, client, sample_game_data):
        """Test elegir jugador objetivo para And Then There Was One More"""
        choose_player_data = ChoosePlayerEventRequest(
            player_id=sample_game_data["player_id"],
            game_id=sample_game_data["game_id"],
            target_player_id=sample_game_data["target_player_id"],
            event_card_id=sample_game_data["event_card_id"],
            secret_id=sample_game_data["secret_id"]
        )

        mock_response = {
            "message": "And Then There Was One More completado exitosamente",
            "event_executed": "and_then_there_was_one_more",
            "game_id": 1,
            "player_id": 1,
            "secret_id": 456,
            "original_player_id": 1,
            "target_player_id": 2,
            #"original_desgracia_social": False,
            #"target_desgracia_social": False
        }

        with patch("app.api.rest.endpoints.choose_player_event_logic", return_value=mock_response) as mock_logic:
            response = client.put("/elegir_jugador_evento", json=choose_player_data.model_dump())
            assert response.status_code == 200
            
            data = response.json()
            assert data["event_executed"] == "and_then_there_was_one_more"
            assert "completado exitosamente" in data["message"]
            assert data["original_player_id"] == 1
            assert data["target_player_id"] == 2
            
            mock_logic.assert_called_once()

    def test_elegir_jugador_evento_jugador_no_existe(self, client):
        """Test cuando el jugador objetivo no existe"""
        choose_player_data = ChoosePlayerEventRequest(
            player_id=1,
            game_id=1,
            target_player_id=999,  # Jugador que no existe
            event_card_id=123,
            secret_id=456
        )

        with patch("app.api.rest.endpoints.choose_player_event_logic") as mock_logic:
            mock_logic.side_effect = HTTPException(
                status_code=404,
                detail="Jugador objetivo no encontrado"
            )
            
            response = client.put("/elegir_jugador_evento", json=choose_player_data.model_dump())
            assert response.status_code == 404
            assert "Jugador objetivo no encontrado" in response.text

    # Tests unitarios para la lógica
    @pytest.mark.asyncio
    async def test_play_and_then_there_was_one_more_success(self, mock_db, sample_revealed_secrets):
        """Test unitario exitoso de play_and_then_there_was_one_more"""
        from app.crud import play_and_then_there_was_one_more

        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.event_active = None

        # Orden: Game -> murderer(None) -> accomplice(None)
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game,  # Game
            None,       # murderer
            None        # accomplice
        ]
        mock_db.query.return_value.filter.return_value.all.return_value = sample_revealed_secrets

        with patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast:
            result = await play_and_then_there_was_one_more(1, 1, 123, mock_db)

            # Verificaciones
            assert result["event_name"] == "and_then_there_was_one_more"
            assert "Elige un secreto revelado" in result["message"]
            assert "available_secrets" in result["additional_data"]
            assert len(result["additional_data"]["available_secrets"]) == 2

            # Verificar que se actualizó el evento activo
            assert mock_game.event_active == "and_then_there_was_one_more"
            mock_db.commit.assert_called_once()

            # Verificar que se envió broadcast
            mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_and_then_there_was_one_more_no_revealed_secrets(self, mock_db):
        """Test cuando no hay secretos revelados"""
        from app.crud import play_and_then_there_was_one_more

        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1

        # Orden: Game -> murderer(None) -> accomplice(None)
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game,  # Game
            None,       # murderer
            None        # accomplice
        ]
        mock_db.query.return_value.filter.return_value.all.return_value = []  # Sin secretos revelados

        # Verificar que lanza excepción
        with pytest.raises(HTTPException) as exc_info:
            await play_and_then_there_was_one_more(1, 1, 123, mock_db)

        assert exc_info.value.status_code == 400
        assert "No hay secretos revelados" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_robar_secreto_event_logic_success(self, mock_db, sample_game_data):
        """Test unitario exitoso de robar_secreto_event_logic"""
        from app.crud import robar_secreto_event_logic

        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.event_active = None

        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 456
        mock_secret.game_id = 1
        mock_secret.player_id = 1
        mock_secret.revealed = True
        mock_secret.description = "6"  # no es "3"/"4"

        # Mock de jugadores
        mock_players = [
            MagicMock(player_id=2, name="Jugador2"),
            MagicMock(player_id=3, name="Jugador3")
        ]

        # Mockear por modelo en lugar de por posición
        def query_side_effect(model, *args, **kwargs):
            q = MagicMock()
            if model is Game:
                q.filter.return_value.first.return_value = mock_game
                return q
            if model is Secret:
                q.filter.return_value.first.return_value = mock_secret
                return q
            if model is Player:
                q.filter.return_value.all.return_value = mock_players
                return q
            return q

        mock_db.query.side_effect = query_side_effect

        choose_data = {
            "player_id": 1,
            "game_id": 1,
            "secret_id": 456,
            "event_card_id": 123
        }

        with patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast:
            result = await robar_secreto_event_logic(choose_data, mock_db)

            # Verificaciones
            assert result["event_executed"] == "and_then_there_was_one_more_choose_player"
            assert "Secreto seleccionado" in result["message"]
            assert result["secret_id"] == 456

            # Verificar que se actualizó el evento activo
            assert mock_game.event_active == "and_then_there_was_one_more_choose_player"
            mock_db.commit.assert_called_once()

            # Verificar que se envió broadcast
            mock_broadcast.assert_called_once()

    @pytest.mark.asyncio
    async def test_apply_and_then_there_was_one_more_success(self, mock_db, sample_game_data):
        """Test unitario exitoso de _apply_and_then_there_was_one_more"""
        from app.crud import _apply_and_then_there_was_one_more

        player_id = 1
        game_id = 1
        secret_id = 456
        target_player_id = 2
        event_card_id = 123

        # Secret inicial (revelado, en el jugador original)
        mock_secret = MagicMock(spec=Secret)
        mock_secret.secret_id = secret_id
        mock_secret.game_id = game_id
        mock_secret.player_id = player_id
        mock_secret.revealed = True
        mock_secret.description = "S"

        # Event card en mano del actor
        mock_event_card = MagicMock(spec=Card)
        mock_event_card.card_id = event_card_id
        mock_event_card.game_id = game_id
        mock_event_card.discarded = False
        mock_event_card.player_id = player_id
        mock_event_card.card_type = "event"
        mock_event_card.description = "22"

        # Deck position_discard "max"
        mock_max_pos = MagicMock()
        mock_max_pos.__getitem__.return_value = 5

        # Fila de Deck para la event card
        mock_deck_row = MagicMock(spec=Deck)

        # Game
        mock_game = MagicMock(spec=Game)
        mock_game.game_id = game_id
        mock_game.event_active = "and_then_there_was_one_more"

        # Side effect por modelo (sin encadenar first().first())
        def query_side_effect(model, *args, **kwargs):
            q = MagicMock()
            if model is Player:
                # murderer / accomplice => None
                q.filter.return_value.first.return_value = None
                return q
            if model is Secret:
                # 1) fetch del secreto por id => first()
                q.filter.return_value.first.return_value = mock_secret
                # 2) listas para desgracia social y broadcast => all()
                q.filter.return_value.all.return_value = [mock_secret]
                return q
            if model is Card:
                # event_card => first()
                q.filter.return_value.first.return_value = mock_event_card
                # descartes (join) => all()
                q.join.return_value.filter.return_value.order_by.return_value.all.return_value = []
                # mano actor => all()
                q.filter.return_value.all.return_value = []
                return q
            if model is Deck:
                # max position_discard
                q.filter.return_value.order_by.return_value.first.return_value = mock_max_pos
                # fila deck de la event card
                q.filter.return_value.first.return_value = mock_deck_row
                return q
            if model is Game:
                q.filter.return_value.first.return_value = mock_game
                return q
            return q

        mock_db.query.side_effect = query_side_effect

        # Evitar serialización real en WS
        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await _apply_and_then_there_was_one_more(
                player_id=player_id,
                game_id=game_id,
                secret_id=secret_id,
                target_player_id=target_player_id,
                event_card_id=event_card_id,
                db=mock_db
            )

        assert result["event_executed"] == "and_then_there_was_one_more"
        assert result["game_id"] == game_id
        assert result["player_id"] == player_id
        assert result["secret_id"] == secret_id
        assert result["original_player_id"] == player_id
        assert result["target_player_id"] == target_player_id
        # Nuevos campos de desgracia social
        #assert "original_desgracia_social" in result
        #assert "target_desgracia_social" in result
        #assert isinstance(result["original_desgracia_social"], bool)
        #assert isinstance(result["target_desgracia_social"], bool)

    @pytest.mark.asyncio
    async def test_flujo_completo_and_then_there_was_one_more(self, mock_db, sample_game_data, sample_revealed_secrets):
        """Test del flujo completo de And Then There Was One More"""
        from app.crud import (
            play_and_then_there_was_one_more,
            robar_secreto_event_logic,
            _apply_and_then_there_was_one_more
        )

        # Mock de la partida
        mock_game = MagicMock()
        mock_game.game_id = 1
        mock_game.event_active = None

        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 456
        mock_secret.game_id = 1
        mock_secret.player_id = 1
        mock_secret.revealed = True

        # Mock de jugadores
        mock_players = [MagicMock(player_id=2, name="Jugador2")]

        # Mock de secretos para desgracia social
        #mock_original_secrets = [MagicMock(revealed=True)]
        #mock_target_secrets = [MagicMock(revealed=False)]

        # Configurar mocks para el flujo completo
        def query_side_effect(*args, **kwargs):
            result = MagicMock()
            
            # Para play_and_then_there_was_one_more
            if len(args) > 0 and args[0] == Game:
                result.filter.return_value.first.return_value = mock_game
            elif len(args) > 0 and args[0] == Secret:
                result.filter.return_value.all.return_value = sample_revealed_secrets
            # Para robar_secreto_event_logic  
            elif hasattr(args[0], '__name__') and args[0].__name__ == 'Secret':
                result.filter.return_value.first.return_value = mock_secret
            else:
                result.filter.return_value.first.return_value = None
                result.filter.return_value.all.return_value = mock_players
                
            return result

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_broadcast, \
             patch("app.crud._apply_and_then_there_was_one_more", new_callable=AsyncMock) as mock_apply:

            mock_apply.return_value = {
                "message": "And Then There Was One More completado exitosamente",
                "event_executed": "and_then_there_was_one_more",
                "game_id": 1,
                "player_id": 1,
                "secret_id": 456,
                "original_player_id": 1,
                "target_player_id": 2,
                #"original_desgracia_social": False,
                #"target_desgracia_social": False
            }

            # Paso 1: Jugar la carta
            result1 = await play_and_then_there_was_one_more(1, 1, 123, mock_db)
            assert result1["event_name"] == "and_then_there_was_one_more"

            # Paso 2: Elegir secreto
            choose_secret_data = {
                "player_id": 1,
                "game_id": 1,
                "secret_id": 456,
                "event_card_id": 123
            }
            result2 = await robar_secreto_event_logic(choose_secret_data, mock_db)
            assert result2["event_executed"] == "and_then_there_was_one_more_choose_player"

            # Paso 3: Elegir jugador (simulado a través del apply)
            result3 = await mock_apply(1, 1, 456, 2, 123, mock_db)
            assert result3["event_executed"] == "and_then_there_was_one_more"

            # Verificar que se llamó a apply con los parámetros correctos
            mock_apply.assert_called_once_with(1, 1, 456, 2, 123, mock_db)

    def test_esquema_elegir_secreto_event_request(self):
        """Test del esquema ElegirSecretoEventRequest"""
        from app.schemas import ElegirSecretoEventRequest
        
        # Test con datos mínimos
        data_minimal = {
            "player_id": 1,
            "game_id": 1,
            "secret_id": 456
        }
        request = ElegirSecretoEventRequest(**data_minimal)
        assert request.player_id == 1
        assert request.game_id == 1
        assert request.secret_id == 456
        assert request.event_card_id is None

        # Test con datos completos
        data_complete = {
            "player_id": 1,
            "game_id": 1,
            "secret_id": 456,
            "event_card_id": 123
        }
        request = ElegirSecretoEventRequest(**data_complete)
        assert request.event_card_id == 123

    def test_esquema_invalido_elegir_secreto_evento(self, client):
        """Test con datos mal formados para /elegir_secreto_evento"""
        invalid_data = {
            "player_id": "no_es_numero",
            "game_id": "tampoco_es_numero",
            "secret_id": "tampoco"
        }
        
        response = client.put("/elegir_secreto_evento", json=invalid_data)
        assert response.status_code == 422  # Unprocessable Entity

    @pytest.mark.asyncio
    async def test_apply_and_then_there_was_one_more_secreto_no_encontrado(self, mock_db):
        from app.crud import _apply_and_then_there_was_one_more
        player_id = 1; game_id = 1; secret_id = 999; target_player_id = 2; event_card_id = 123

        def query_side_effect(model, *args, **kwargs):
            q = MagicMock()
            if model is Player:
                q.filter.return_value.first.return_value = None
                return q
            if model is Secret:
                q.filter.return_value.first.return_value = None  # No existe
                return q
            if model is Game:
                mock_game = MagicMock(spec=Game)
                mock_game.game_id = game_id
                mock_game.event_active = "and_then_there_was_one_more"
                q.filter.return_value.first.return_value = mock_game
                return q
            return q

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            with pytest.raises(HTTPException) as exc:
                await _apply_and_then_there_was_one_more(
                    player_id, game_id, secret_id, target_player_id, event_card_id, mock_db
                )

        assert exc.value.status_code == 404
        assert "Secreto no encontrado" in str(exc.value.detail)

    @pytest.mark.asyncio
    async def test_apply_and_then_there_was_one_more_error_database(self, mock_db, sample_game_data):
        """Test cuando hay error de base de datos en _apply_and_then_there_was_one_more"""
        from app.crud import _apply_and_then_there_was_one_more

        # Mock del secreto
        mock_secret = MagicMock()
        mock_secret.secret_id = 456
        mock_secret.game_id = 1
        mock_secret.player_id = 1
        mock_secret.revealed = True

        # Configurar mocks
        mock_db.query.return_value.filter.return_value.first.return_value = mock_secret
        mock_db.commit.side_effect = Exception("Error de base de datos")

        with pytest.raises(HTTPException) as exc_info:
            await _apply_and_then_there_was_one_more(1, 1, 456, 2, 123, mock_db)

        assert exc_info.value.status_code == 500
        assert "Error al aplicar And Then There Was One More" in str(exc_info.value.detail)
        mock_db.rollback.assert_called_once()

if __name__ == "__main__":
    pytest.main([__file__, "-v"])