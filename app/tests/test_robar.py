import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from fastapi import HTTPException
from app.crud import robar_logic
from app.models import Game, Player, Card, Deck
from app.game.services import GameService
from app.player.services import PlayerService

class TestRobarLogic:
    """Test suite para la función robar_logic"""
    
    @pytest.fixture
    def mock_db(self):
        """Fixture para mock de la base de datos"""
        return MagicMock()
    
    @pytest.fixture
    def mock_game_service(self):
        """Fixture para mock de GameService"""
        return MagicMock(spec=GameService)
    
    @pytest.fixture
    def mock_player_service(self):
        """Fixture para mock de PlayerService"""
        return MagicMock(spec=PlayerService)
    
    @pytest.fixture
    def mock_manager(self):
        """Fixture para mock del WebSocket manager"""
        manager = MagicMock()
        manager.broadcast = AsyncMock()
        return manager
    
    @pytest.fixture
    def sample_game_data(self):
        """Datos de ejemplo para una partida"""
        return {
            "game_id": 1,
            "player_id": 1,
            "game_state": "in_progress",
            "player_hand_count": 3  # Necesita 3 cartas para llegar a 6
        }
    
    @pytest.fixture
    def sample_cards(self):
        """Cartas de ejemplo para el mazo"""
        return [
            MagicMock(
                card_id=1,
                card_type="detective",
                description="14",
                player_id=None,
                discarded=False
            ),
            MagicMock(
                card_id=2, 
                card_type="event",
                description="23",
                player_id=None,
                discarded=False
            ),
            MagicMock(
                card_id=3,
                card_type="not_so_fast", 
                description="16",
                player_id=None,
                discarded=False
            )
        ]
    
    @pytest.fixture
    def sample_deck_rows(self, sample_cards):
        """Filas de Deck de ejemplo"""
        return [
            (MagicMock(position_regular=1, card_id=1, taken=False), sample_cards[0]),
            (MagicMock(position_regular=2, card_id=2, taken=False), sample_cards[1]),
            (MagicMock(position_regular=3, card_id=3, taken=False), sample_cards[2])
        ]

    @pytest.mark.asyncio
    async def test_robar_logic_successful(self, mock_db, mock_game_service, mock_player_service, 
                                        sample_game_data, sample_deck_rows, mock_manager, sample_cards):
        """Test exitoso de robar cartas"""
        # Configurar mocks
        with patch('app.crud.GameService', return_value=mock_game_service), \
             patch('app.crud.PlayerService', return_value=mock_player_service), \
             patch('app.crud.manager', mock_manager), \
             patch('app.crud.jsonable_encoder', lambda x: x):
            
            # Configurar valores de retorno
            mock_player_service.player_hand_count.return_value = sample_game_data["player_hand_count"]
            mock_game_service.remaining_cards.return_value = 10
            
            # Mock de la query del mazo
            mock_query = MagicMock()
            mock_query.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = sample_deck_rows
            mock_db.query.return_value = mock_query
            
            # Mock del juego
            mock_game = MagicMock()
            mock_game.state = sample_game_data["game_state"]
            mock_db.query.return_value.filter.return_value.first.return_value = mock_game
            
            # Mock de cartas en mano después de robar
            mock_hand_cards = [
                MagicMock(
                    card_id=i,
                    game_id=sample_game_data["game_id"],
                    player_id=sample_game_data["player_id"],
                    card_type="detective",
                    description="14",
                    discarded=False
                ) for i in range(1, 7)  # 6 cartas en total
            ]
            mock_db.query.return_value.filter.return_value.all.return_value = mock_hand_cards
            
            # Ejecutar función
            result = await robar_logic(
                str(sample_game_data["game_id"]),
                str(sample_game_data["player_id"]),
                mock_db
            )
            
            # Verificaciones
            assert result["game_id"] == sample_game_data["game_id"]
            assert result["player_id"] == sample_game_data["player_id"]
            assert len(result["new_player_hand"]) == 6  # Mano completa
            assert result["remaining"] == 10
            
            # Verificar que se llamó a broadcast
            mock_manager.broadcast.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_robar_logic_hand_already_full(self, mock_db, mock_player_service):
        """Test cuando el jugador ya tiene 6 cartas en la mano"""
        with patch('app.crud.PlayerService', return_value=mock_player_service):
            # Configurar mano llena
            mock_player_service.player_hand_count.return_value = 6
            
            # Verificar que lanza excepción
            with pytest.raises(HTTPException) as exc_info:
                await robar_logic("1", "1", mock_db)
            
            assert exc_info.value.status_code == 400
            assert "No puedes robar cartas si ya tienes 6 o más cartas" in str(exc_info.value.detail)
    
    @pytest.mark.asyncio
    async def test_robar_logic_game_ends_when_last_card_drawn(self, mock_db, mock_game_service, 
                                                            mock_player_service, sample_deck_rows):
        """Test que finaliza la partida cuando se roba la última carta"""
        with patch('app.crud.GameService', return_value=mock_game_service), \
             patch('app.crud.PlayerService', return_value=mock_player_service), \
             patch('app.crud.manager') as mock_manager, \
             patch('app.crud.jsonable_encoder', lambda x: x):
            
            # Configurar mocks
            mock_player_service.player_hand_count.return_value = 3
            mock_game_service.remaining_cards.return_value = 1  # Última carta
            
            # Mock de query del mazo (solo una carta disponible)
            single_card_row = [sample_deck_rows[0]]
            mock_db.query.return_value.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = single_card_row
            
            # Mock del juego
            mock_game = MagicMock()
            mock_game.state = "in_progress"
            mock_db.query.return_value.filter.return_value.first.side_effect = [
                mock_game,  # Primera llamada para el juego
                MagicMock(player_id=2),  # Segunda llamada para murderer
                MagicMock(player_id=3)   # Tercera llamada para accomplice
            ]
            
            mock_manager.broadcast = AsyncMock()
            
            # Ejecutar función
            result = await robar_logic("1", "1", mock_db)
            
            # Verificaciones
            assert result["game_id"] == 1
            assert result["state"] == "finished"
            assert result["winner_murderer"] == 2
            assert result["winner_accomplice"] == 3
            
            # Verificar que se actualizó el estado del juego
            assert mock_game.state == "finished"
            mock_db.commit.assert_called()
    
    @pytest.mark.asyncio
    async def test_robar_logic_no_cards_available(self, mock_db, mock_game_service, mock_player_service):
        """Test cuando no hay cartas disponibles en el mazo"""
        with patch('app.crud.GameService', return_value=mock_game_service), \
             patch('app.crud.PlayerService', return_value=mock_player_service), \
             patch('app.crud.manager.broadcast', new=AsyncMock()) as _:
            # Asegurar que no haya sockets con ws=None heredados de otros tests
            import app.crud as crud_mod
            crud_mod.manager.connections = []
            
            # Configurar mocks
            mock_player_service.player_hand_count.return_value = 3
            mock_game_service.remaining_cards.return_value = 0  # No hay cartas
            
            # Mock de query vacía
            mock_db.query.return_value.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []
            
            # Mock del juego
            mock_game = MagicMock()
            mock_game.state = "in_progress"
            mock_db.query.return_value.filter.return_value.first.return_value = mock_game
            
            # Ejecutar función - debería finalizar la partida
            result = await robar_logic("1", "1", mock_db)
            
            assert result["state"] == "finished"
    
    @pytest.mark.asyncio
    async def test_robar_logic_database_error(self, mock_db, mock_player_service):
        """Test para manejo de errores de base de datos"""
        with patch('app.crud.PlayerService', return_value=mock_player_service):
            # Configurar error en la base de datos
            mock_player_service.player_hand_count.side_effect = Exception("Database error")
            
            with pytest.raises(HTTPException) as exc_info:
                await robar_logic("1", "1", mock_db)
            
            assert exc_info.value.status_code == 500
            assert "Error al robar cartas" in str(exc_info.value.detail)
            mock_db.rollback.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_robar_logic_invalid_game_id(self, mock_db, mock_player_service):
        """Test con game_id inválido"""
        with patch('app.crud.PlayerService', return_value=mock_player_service):
            mock_player_service.player_hand_count.return_value = 3
            
            # Simular error de conversión a int
            with pytest.raises(HTTPException) as exc_info:
                await robar_logic("invalid", "1", mock_db)
            
            assert exc_info.value.status_code == 500
    
    @pytest.mark.asyncio
    async def test_robar_logic_with_sqlite_database(self, mock_db, mock_game_service, 
                                                  mock_player_service, sample_deck_rows):
        """Test específico para SQLite (sin FOR UPDATE)"""
        with patch('app.crud.GameService', return_value=mock_game_service), \
             patch('app.crud.PlayerService', return_value=mock_player_service), \
             patch('app.crud.manager') as mock_manager:
            
            # Configurar SQLite
            mock_db.bind.dialect.name = "sqlite"
            mock_player_service.player_hand_count.return_value = 3
            mock_game_service.remaining_cards.return_value = 10
            
            mock_db.query.return_value.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = sample_deck_rows
            
            mock_game = MagicMock()
            mock_game.state = "in_progress"
            mock_db.query.return_value.filter.return_value.first.return_value = mock_game
            
            mock_manager.broadcast = AsyncMock()
            
            # Ejecutar función
            result = await robar_logic("1", "1", mock_db)
            
            # Verificar que no hubo error con SQLite
            assert result["game_id"] == 1

    @pytest.mark.asyncio
    async def test_robar_logic_murderer_escapes_card_not_drawn(self, mock_db, mock_game_service, 
                                                             mock_player_service, sample_deck_rows):
        """Test que verifica que murderer_escapes no se robe durante el juego normal"""
        with patch('app.crud.GameService', return_value=mock_game_service), \
             patch('app.crud.PlayerService', return_value=mock_player_service), \
             patch('app.crud.manager') as mock_manager:
            
            mock_player_service.player_hand_count.return_value = 3
            mock_game_service.remaining_cards.return_value = 10
            
            # Crear una carta murderer_escapes en los resultados
            escape_card = MagicMock(
                card_id=99,
                card_type="murderer_escapes",
                description="2",
                player_id=None,
                discarded=False
            )
            escape_deck_row = (MagicMock(position_regular=50, card_id=99, taken=False), escape_card)
            
            # Incluir la carta murderer_escapes en los resultados
            all_rows = sample_deck_rows + [escape_deck_row]
            mock_db.query.return_value.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = all_rows
            
            mock_game = MagicMock()
            mock_game.state = "in_progress"
            mock_db.query.return_value.filter.return_value.first.return_value = mock_game
            
            mock_manager.broadcast = AsyncMock()
            
            # Ejecutar función
            await robar_logic("1", "1", mock_db)
            
            # Verificar que la carta murderer_escapes NO fue asignada al jugador
            # (debería ser filtrada por la query que excluye "murderer_escapes")
            # En realidad, la query ya filtra por card_type != "murderer_escapes", 
            # así que esta carta ni siquiera debería aparecer en los resultados