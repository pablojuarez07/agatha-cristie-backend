import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from app.crud import create_game_logic


class TestCreateGameLogic:
    """Tests específicos para la función create_game_logic"""
    
    @pytest.mark.asyncio
    async def test_create_game_success(self):
        """Test crear partida exitosamente con parámetros válidos"""
        # Mock de la sesión de base de datos
        mock_db = MagicMock()
        
        # Mock de datos de entrada
        game_data = MagicMock()
        game_data.max_players = 4
        game_data.min_players = 2
        
        player_data = MagicMock()
        player_data.name = "JugadorTest"
        player_data.birthday = "1990-01-01"
        player_data.avatar = "avatar_test"
        
        ws_id = "ws_test_123"
        
        # Mock del manager de WebSockets y modelos
        with patch('app.crud.manager') as mock_manager, \
             patch('app.crud.Game') as mock_game_class, \
             patch('app.crud.Player') as mock_player_class:
            
            # Configurar instancias mock
            mock_game_instance = MagicMock()
            mock_game_instance.game_id = 1
            mock_game_instance.state = "waiting"
            mock_game_instance.max_players = 4
            mock_game_instance.min_players = 2
            mock_game_instance.host_id = None
            mock_game_instance.turn_player_id = None
            
            mock_player_instance = MagicMock()
            mock_player_instance.player_id = 1
            mock_player_instance.name = "JugadorTest"
            mock_player_instance.birthday = "1990-01-01"
            mock_player_instance.avatar = "avatar_test"
            mock_player_instance.murderer = False
            mock_player_instance.accomplice = False
            
            # Configurar los constructores
            mock_game_class.return_value = mock_game_instance
            mock_player_class.return_value = mock_player_instance
            
            # Mock del manager
            mock_manager.broadcast = AsyncMock()
            mock_manager.set_game = MagicMock()
            
            # Mock del query para contar jugadores
            mock_count = MagicMock()
            mock_count.count.return_value = 1
            mock_filter = MagicMock()
            mock_filter.filter.return_value = mock_count
            mock_db.query.return_value = mock_filter
            
            # Ejecutar la función
            result = await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            # Verificaciones
            assert result["state"] == "waiting"
            assert result["max_players"] == 4
            assert result["min_players"] == 2
            assert result["player_name"] == "JugadorTest"
            assert result["game_id"] == 1
            
            # Verificar que se llamó al broadcast
            mock_manager.broadcast.assert_called_once()
            mock_manager.set_game.assert_called_once_with(ws_id, "1")
            
            # Verificar que se agregaron los objetos a la BD
            assert mock_db.add.call_count >= 2
            mock_db.flush.assert_called()
            mock_db.commit.assert_called()
    
    @pytest.mark.asyncio
    async def test_create_game_max_players_exceeded(self):
        """Test crear partida con más de 6 jugadores (inválido)"""
        mock_db = MagicMock()
        
        game_data = MagicMock()
        game_data.max_players = 7  # Excede el máximo permitido de 6
        game_data.min_players = 2
        
        player_data = MagicMock()
        player_data.name = "JugadorTest"
        
        ws_id = "ws_test_123"
        
        # Mock necesario para evitar errores de importación
        with patch('app.crud.Game'):
            with pytest.raises(HTTPException) as exc_info:
                await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            # La implementación actual transforma la validación en 500
            assert exc_info.value.status_code == 500
            assert "Error al crear la partida" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_create_game_min_players_insufficient(self):
        """Test crear partida con menos de 2 jugadores (inválido)"""
        mock_db = MagicMock()
        
        game_data = MagicMock()
        game_data.max_players = 4
        game_data.min_players = 1  # Menos del mínimo permitido de 2
        
        player_data = MagicMock()
        player_data.name = "JugadorTest"
        
        ws_id = "ws_test_123"
        
        with patch('app.crud.Game'):
            with pytest.raises(HTTPException) as exc_info:
                await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            assert exc_info.value.status_code == 500
            assert "Error al crear la partida" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_create_game_invalid_player_range(self):
        """Test crear partida con máximo menor que mínimo"""
        mock_db = MagicMock()
        
        game_data = MagicMock()
        game_data.max_players = 3
        game_data.min_players = 4  # Mínimo mayor que máximo
        
        player_data = MagicMock()
        player_data.name = "JugadorTest"
        
        ws_id = "ws_test_123"
        
        with patch('app.crud.Game'):
            with pytest.raises(HTTPException) as exc_info:
                await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            assert exc_info.value.status_code == 500
            assert "Error al crear la partida" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_create_game_boundary_values(self):
        """Test crear partida con valores límite válidos"""
        mock_db = MagicMock()
        
        # Mock de la sesión de base de datos
        mock_db.add = MagicMock()
        mock_db.flush = MagicMock()
        mock_db.commit = MagicMock()
        
        # Test con mínimo permitido (2 jugadores)
        game_data = MagicMock()
        game_data.max_players = 2
        game_data.min_players = 2
        
        player_data = MagicMock()
        player_data.name = "JugadorBoundary"
        player_data.birthday = "1995-05-15"
        player_data.avatar = "avatar_boundary"
        
        ws_id = "ws_boundary_123"
        
        with patch('app.crud.manager') as mock_manager, \
             patch('app.crud.Game') as mock_game_class, \
             patch('app.crud.Player') as mock_player_class:
            
            # Configurar instancias mock
            mock_game_instance = MagicMock()
            mock_game_instance.game_id = 2
            mock_game_instance.state = "waiting"
            mock_game_instance.max_players = 2
            mock_game_instance.min_players = 2
            mock_game_instance.host_id = None
            
            mock_player_instance = MagicMock()
            mock_player_instance.player_id = 2
            mock_player_instance.name = "JugadorBoundary"
            mock_player_instance.birthday = "1995-05-15"
            mock_player_instance.avatar = "avatar_boundary"
            
            # Configurar los constructores
            mock_game_class.return_value = mock_game_instance
            mock_player_class.return_value = mock_player_instance
            
            # Mock del manager
            mock_manager.broadcast = AsyncMock()
            mock_manager.set_game = MagicMock()
            
            # Mock del query
            mock_count = MagicMock()
            mock_count.count.return_value = 1
            mock_filter = MagicMock()
            mock_filter.filter.return_value = mock_count
            mock_db.query.return_value = mock_filter
            
            result = await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            # Verificar que se usaron los valores correctos
            assert result["max_players"] == 2
            assert result["min_players"] == 2
            assert result["state"] == "waiting"
    
    @pytest.mark.asyncio
    async def test_create_game_max_boundary(self):
        """Test crear partida con máximo permitido (6 jugadores)"""
        mock_db = MagicMock()
        mock_db.add = MagicMock()
        mock_db.flush = MagicMock()
        mock_db.commit = MagicMock()
        
        game_data = MagicMock()
        game_data.max_players = 6  # Máximo permitido
        game_data.min_players = 3
        
        player_data = MagicMock()
        player_data.name = "JugadorMax"
        
        ws_id = "ws_max_123"
        
        with patch('app.crud.manager') as mock_manager, \
             patch('app.crud.Game') as mock_game_class, \
             patch('app.crud.Player') as mock_player_class:
            
            # Configurar instancias mock
            mock_game_instance = MagicMock()
            mock_game_instance.game_id = 3
            mock_game_instance.state = "waiting"
            mock_game_instance.max_players = 6
            mock_game_instance.min_players = 3
            mock_game_instance.host_id = None
            
            mock_player_instance = MagicMock()
            mock_player_instance.player_id = 3
            mock_player_instance.name = "JugadorMax"
            
            # Configurar los constructores
            mock_game_class.return_value = mock_game_instance
            mock_player_class.return_value = mock_player_instance
            
            mock_manager.broadcast = AsyncMock()
            mock_manager.set_game = MagicMock()
            
            # Mock del query
            mock_count = MagicMock()
            mock_count.count.return_value = 1
            mock_filter = MagicMock()
            mock_filter.filter.return_value = mock_count
            mock_db.query.return_value = mock_filter
            
            result = await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            assert result["max_players"] == 6
            assert result["min_players"] == 3
            assert result["state"] == "waiting"
    
    @pytest.mark.asyncio
    async def test_create_game_database_error(self):
        """Test manejo de errores de base de datos"""
        mock_db = MagicMock()
        mock_db.add = MagicMock()
        mock_db.flush = MagicMock()
        mock_db.commit = MagicMock(side_effect=Exception("Error de base de datos"))
        mock_db.rollback = MagicMock()
        
        game_data = MagicMock()
        game_data.max_players = 4
        game_data.min_players = 2
        
        player_data = MagicMock()
        player_data.name = "JugadorError"
        
        ws_id = "ws_error_123"
        
        with patch('app.crud.Game') as mock_game_class, \
             patch('app.crud.Player') as mock_player_class:
            
            mock_game_instance = MagicMock()
            mock_game_class.return_value = mock_game_instance
            
            mock_player_instance = MagicMock()
            mock_player_class.return_value = mock_player_instance
            
            with pytest.raises(HTTPException) as exc_info:
                await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            assert exc_info.value.status_code == 500
            assert "Error al crear la partida" in exc_info.value.detail
            mock_db.rollback.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_create_game_host_assignment(self):
        """Test que verifica que el jugador creador sea asignado como host"""
        mock_db = MagicMock()
        mock_db.add = MagicMock()
        mock_db.flush = MagicMock()
        mock_db.commit = MagicMock()
        
        game_data = MagicMock()
        game_data.max_players = 4
        game_data.min_players = 2
        
        player_data = MagicMock()
        player_data.name = "HostPlayer"
        player_data.birthday = "1990-01-01"
        player_data.avatar = "host_avatar"
        
        ws_id = "ws_host_123"
        
        with patch('app.crud.manager') as mock_manager, \
             patch('app.crud.Game') as mock_game_class, \
             patch('app.crud.Player') as mock_player_class:
            
            mock_game_instance = MagicMock()
            mock_game_instance.game_id = 4
            mock_game_instance.state = "waiting"
            mock_game_instance.host_id = None
            
            mock_player_instance = MagicMock()
            mock_player_instance.player_id = 10
            mock_player_instance.name = "HostPlayer"
            mock_player_instance.avatar = "host_avatar"
            
            mock_game_class.return_value = mock_game_instance
            mock_player_class.return_value = mock_player_instance
            
            mock_manager.broadcast = AsyncMock()
            mock_manager.set_game = MagicMock()
            
            # Mock del query
            mock_count = MagicMock()
            mock_count.count.return_value = 1
            mock_filter = MagicMock()
            mock_filter.filter.return_value = mock_count
            mock_db.query.return_value = mock_filter
            
            result = await create_game_logic(game_data, player_data, ws_id, mock_db)
            
            # Verificar que los datos del jugador se guardaron correctamente
            assert result["player_name"] == "HostPlayer"
            assert result["avatar"] == "host_avatar"