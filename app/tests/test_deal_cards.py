# app/tests/test_deal_cards.py
import pytest
from unittest.mock import Mock, patch
from fastapi import HTTPException
from app.crud import deal_cards_to_players_logic

def test_deal_cards_to_players_logic():
    # Mock de la base de datos
    mock_db = Mock()
    
    # Mock de jugadores con listas de cartas VACÍAS (ANTES)
    mock_players = [
        Mock(player_id=1, name="Jugador 1", cards=[]),
        Mock(player_id=2, name="Jugador 2", cards=[]),
        Mock(player_id=3, name="Jugador 3", cards=[])
    ]
    
    # Mock de cartas específicas para cada jugador (DESPUÉS)
    mock_cards_jugador1 = [Mock(card_id=i, card_type="arma", description=f"Arma {i}") for i in range(1, 7)]
    mock_cards_jugador2 = [Mock(card_id=i, card_type="lugar", description=f"Lugar {i}") for i in range(7, 13)]
    mock_cards_jugador3 = [Mock(card_id=i, card_type="sospechoso", description=f"Sospechoso {i}") for i in range(13, 19)]
    
    with patch('app.crud.GameService') as mock_game_service_class:
        mock_game_service_instance = Mock()
        mock_game_service_class.return_value = mock_game_service_instance
        
        # Configurar give_normal_card para retornar diferentes cartas por jugador
        mock_game_service_instance.give_normal_card.side_effect = [
            mock_cards_jugador1,
            mock_cards_jugador2, 
            mock_cards_jugador3
        ]
        
        # Configurar los mocks de la base de datos
        mock_db.query.return_value.filter.return_value.all.return_value = mock_players
        
        print("=== ANTES DEL REPARTO ===")
        for i, player in enumerate(mock_players, 1):
            print(f"Jugador {i} (ID: {player.player_id}): {len(player.cards)} cartas")
        
        # Ejecutar la función
        deal_cards_to_players_logic(1, mock_db)
        
        print("=== DESPUÉS DEL REPARTO ===")
        for i, (player, cards_asignadas) in enumerate(zip(mock_players, [mock_cards_jugador1, mock_cards_jugador2, mock_cards_jugador3]), 1):
            print(f"Jugador {i} (ID: {player.player_id}): {len(cards_asignadas)} cartas")
            for j, carta in enumerate(cards_asignadas, 1):
                print(f"  Carta {j}: {carta.card_type} - {carta.description}")
        
        # Verificaciones
        assert mock_game_service_instance.give_normal_card.call_count == 3
        mock_db.commit.assert_called_once()

def test_deal_cards_no_players():
    mock_db = Mock()
    mock_db.query.return_value.filter.return_value.all.return_value = []
    
    with pytest.raises(HTTPException) as exc_info:
        deal_cards_to_players_logic(1, mock_db)
    
    assert exc_info.value.status_code == 404
    assert "No hay jugadores" in exc_info.value.detail

def test_deal_cards_service_error():
    mock_db = Mock()
    mock_players = [Mock(player_id=1, name="Jugador 1", cards=[])]
    
    with patch('app.crud.GameService') as mock_game_service_class:
        mock_game_service_instance = Mock()
        mock_game_service_class.return_value = mock_game_service_instance
        mock_game_service_instance.give_normal_card.side_effect = Exception("Error de BD")
        
        mock_db.query.return_value.filter.return_value.all.return_value = mock_players
        
        print("=== TEST ERROR - ANTES ===")
        print(f"Jugador 1: {len(mock_players[0].cards)} cartas")
        
        with pytest.raises(HTTPException) as exc_info:
            deal_cards_to_players_logic(1, mock_db)
        
        print("=== TEST ERROR - DESPUÉS ===")  
        print(f"Jugador 1: {len(mock_players[0].cards)} cartas (deberían seguir en 0 por el rollback)")
        
        assert exc_info.value.status_code == 500
        mock_db.rollback.assert_called_once()