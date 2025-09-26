# tests/test_mano_jugador_fixed.py
import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from main import app
from app.schemas import PlayerHandResponse
from app.database import get_db
from fastapi import HTTPException, status
from app.models import Game, Player, Card  # Importar modelos para los mocks

@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

class TestPlayerHandEndpoint:
    """Tests para el endpoint /jugador/{player_id}/partida/{game_id}/mano"""
    
    def test_obtener_mano_jugador_exitoso(self, client):
        """Test caso exitoso: jugador con cartas en mano"""
        mock_response = {
            "player_id": 1,
            "game_id": 1,
            "hand": [
                {
                    "card_id": 101,
                    "game_id": 1,
                    "player_id": 1,
                    "card_type": "arma",
                    "description": "Candelabro",
                    "discarded": False
                }
            ],
            "discarded_cards": []
        }

        with patch("app.api.rest.endpoints.get_player_hand_logic", return_value=mock_response):
            response = client.get("/jugador/1/partida/1/mano")
            assert response.status_code == 200
            data = response.json()
            assert data["player_id"] == 1
            assert data["game_id"] == 1

    # Los otros tests del endpoint están bien...
    # ... (mantener los tests que ya pasan)

class TestGetPlayerHandLogic:
    """Tests unitarios CORREGIDOS para la función get_player_hand_logic"""
    
    def test_get_player_hand_logic_exitosa(self):
        """Test unitario de la lógica de negocio - CORREGIDO"""
        from app.crud import get_player_hand_logic
        
        # Mock de la base de datos
        mock_db = MagicMock()
        
        #  MOCK CORRECTO: Crear mocks para partida y jugador
        mock_game = MagicMock(spec=Game)
        mock_game.game_id = 1
        
        mock_player = MagicMock(spec=Player) 
        mock_player.player_id = 1
        mock_player.game_id = 1  #  IMPORTANTE: debe coincidir con game_id
        
        # Mock de cartas en mano
        mock_hand_cards = [
            MagicMock(
                card_id=101, game_id=1, player_id=1,
                card_type="arma", description="Candelabro", discarded=False
            )
        ]
        
        # Mock de cartas descartadas
        mock_discarded_cards = [
            MagicMock(
                card_id=102, game_id=1, player_id=1, 
                card_type="lugar", description="Sala de billar", discarded=True
            )
        ]
        
        #  CONFIGURAR MOCKS EN ORDEN CORRECTO:
        # 1. Verificación de partida
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game,    # Primera llamada: verificar partida
            mock_player,  # Segunda llamada: verificar jugador
        ]
        
        # 2. Consulta de cartas
        mock_db.query.return_value.filter.return_value.all.side_effect = [
            mock_hand_cards,      # Cartas en mano
            mock_discarded_cards  # Cartas descartadas
        ]
        
        # Ejecutar la función
        result = get_player_hand_logic(1, 1, mock_db)
        
        # Verificar resultados
        assert result["player_id"] == 1
        assert result["game_id"] == 1
        assert len(result["hand"]) == 1
        assert len(result["discarded_cards"]) == 1
        assert result["hand"][0]["card_id"] == 101
        assert result["discarded_cards"][0]["card_id"] == 102
        
        # Verificar que se hicieron las queries correctas
        assert mock_db.query.call_count >= 4  # partida + jugador + 2 consultas de cartas

    def test_get_player_hand_logic_sin_cartas(self):
        """Test cuando no hay cartas - CORREGIDO"""
        from app.crud import get_player_hand_logic
        
        mock_db = MagicMock()
        
        # Mocks para verificaciones
        mock_game = MagicMock()
        mock_game.game_id = 1
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.game_id = 1  #  Coincide con game_id
        
        # Configurar mocks
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game,    # Partida existe
            mock_player   # Jugador existe y pertenece a partida
        ]
        
        # Cartas vacías
        mock_db.query.return_value.filter.return_value.all.return_value = []
        
        result = get_player_hand_logic(1, 1, mock_db)
        
        assert result["player_id"] == 1
        assert result["game_id"] == 1
        assert len(result["hand"]) == 0
        assert len(result["discarded_cards"]) == 0

    def test_get_player_hand_logic_error_base_datos(self):
        """Test cuando hay error en la base de datos - CORREGIDO"""
        from app.crud import get_player_hand_logic
        
        mock_db = MagicMock()
        
        # Simular error en la primera verificación
        mock_db.query.side_effect = Exception("Error de conexión")
        
        with pytest.raises(HTTPException) as exc_info:
            get_player_hand_logic(1, 1, mock_db)
        
        assert exc_info.value.status_code == 500
        assert "Error al obtener la mano del jugador" in str(exc_info.value.detail)

    def test_get_player_hand_logic_estructura_correcta(self):
        """Test que verifica la estructura de la respuesta - CORREGIDO"""
        from app.crud import get_player_hand_logic
        
        mock_db = MagicMock()
        
        # Mocks para verificaciones
        mock_game = MagicMock()
        mock_game.game_id = 1
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.game_id = 1
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game, mock_player
        ]
        mock_db.query.return_value.filter.return_value.all.return_value = []
        
        result = get_player_hand_logic(1, 1, mock_db)
        
        # Verificar que tiene todas las keys esperadas
        expected_keys = {"player_id", "game_id", "hand", "discarded_cards"}
        assert set(result.keys()) == expected_keys
        
        # Verificar tipos de datos
        assert isinstance(result["player_id"], int)
        assert isinstance(result["game_id"], int)
        assert isinstance(result["hand"], list)
        assert isinstance(result["discarded_cards"], list)

    def test_get_player_hand_logic_partida_no_existe(self):
        """Test cuando la partida no existe"""
        from app.crud import get_player_hand_logic
        
        mock_db = MagicMock()
        
        # Partida no existe
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        with pytest.raises(HTTPException) as exc_info:
            get_player_hand_logic(1, 1, mock_db)
        
        assert exc_info.value.status_code == 404
        assert "Partida no encontrada" in str(exc_info.value.detail)

    def test_get_player_hand_logic_jugador_no_existe(self):
        """Test cuando el jugador no existe"""
        from app.crud import get_player_hand_logic
        
        mock_db = MagicMock()
        
        # Partida existe, jugador no existe
        mock_game = MagicMock()
        mock_game.game_id = 1
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game,  # Partida existe
            None       # Jugador no existe
        ]
        
        with pytest.raises(HTTPException) as exc_info:
            get_player_hand_logic(1, 1, mock_db)
        
        assert exc_info.value.status_code == 404
        assert "Jugador no encontrado" in str(exc_info.value.detail)

    def test_get_player_hand_logic_jugador_no_pertenece(self):
        """Test cuando el jugador no pertenece a la partida"""
        from app.crud import get_player_hand_logic
        
        mock_db = MagicMock()
        
        # Mocks con game_id diferente
        mock_game = MagicMock()
        mock_game.game_id = 1
        
        mock_player = MagicMock()
        mock_player.player_id = 1
        mock_player.game_id = 999  #  Diferente a game_id=1
        
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            mock_game,    # Partida existe (id=1)
            mock_player   # Jugador existe pero pertenece a partida 999
        ]
        
        with pytest.raises(HTTPException) as exc_info:
            get_player_hand_logic(1, 1, mock_db)  # Busca en partida 1
        
        assert exc_info.value.status_code == 404
        assert "no pertenece a esta partida" in str(exc_info.value.detail)

class TestPlayerHandIntegration:
    """Tests de integración más realistas"""
    
    def test_mano_jugador_flow_completo(self, client):
        """Test que simula un flujo completo"""
        mock_response = {
            "player_id": 5,
            "game_id": 2,
            "hand": [
                {
                    "card_id": 301,
                    "game_id": 2,
                    "player_id": 5,
                    "card_type": "arma",
                    "description": "Revólver",
                    "discarded": False
                }
            ],
            "discarded_cards": []
        }

        with patch("app.api.rest.endpoints.get_player_hand_logic", return_value=mock_response):
            response = client.get("/jugador/5/partida/2/mano")
            assert response.status_code == 200
            
            data = response.json()
            assert data["player_id"] == 5
            assert data["game_id"] == 2

    def test_endpoint_con_datos_reales(self, client):
        """Test con datos que simulan el juego real"""
        mock_response = {
            "player_id": 1,
            "game_id": 1,
            "hand": [
                {
                    "card_id": 1,
                    "game_id": 1,
                    "player_id": 1,
                    "card_type": "sospechoso",
                    "description": "Srta. Escarlata",
                    "discarded": False
                }
            ],
            "discarded_cards": []
        }

        with patch("app.api.rest.endpoints.get_player_hand_logic", return_value=mock_response):
            response = client.get("/jugador/1/partida/1/mano")
            assert response.status_code == 200
            
            data = response.json()
            # Validar contra el schema de Pydantic
            try:
                PlayerHandResponse(**data)
                assert True
            except Exception as e:
                pytest.fail(f"Response no coincide con el schema: {e}")

def test_player_hand_schema_validation():
    """Test específico para validar el schema de respuesta"""
    valid_data = {
        "player_id": 1,
        "game_id": 1,
        "hand": [
            {
                "card_id": 1,
                "game_id": 1,
                "player_id": 1,
                "card_type": "arma",
                "description": "Candelabro",
                "discarded": False
            }
        ],
        "discarded_cards": []
    }
    
    response = PlayerHandResponse(**valid_data)
    assert response.player_id == 1
    assert len(response.hand) == 1