from typing import List, Dict
from urllib import request
from fastapi import HTTPException, status
from app.models import Game, Player, Card, Secret

def get_all_games_logic() -> List[Dict]:
    """Obtener todas las partidas"""
    return True

def get_lobby_logic(game_id: int) -> Dict:
    """Obtener información del lobby"""
    return True

def get_game_started_logic(game_id: int) -> Dict:
    """Obtener información de partida iniciada"""
    return True

def create_game_logic(game_data) -> Dict:
    """Crear una nueva partida"""
    # agarra toda la data de la partida y la guarda en la base de datos
    # agarra la data del jugador que crea la partida y la guarda en la base de datos
    # asigna la partida al jugador
    # edito el ws con el id de la partida
    # manda la data de la partida al jugador que la creo
    # game_data tiene esto: game, player, ws_id, db

    db_game = Game(
        state="waiting",
        max_players=game_data.game.max_players,
        min_players=game_data.game.min_players,
    )
    db_player = Player(
        name=game_data.player.name,
        birthday=game_data.player.birthday,
        avatar=game_data.player.avatar,
        murderer=game_data.player.murderer
    )

    return True

def join_game_logic(join_data) -> Dict:
    """Unirse a una partida existente"""
    return True

# Funciones auxiliares
def get_all_players():
    """Obtener todos los jugadores (simulación)"""
    return True

def get_all_games():
    """Obtener todas las partidas (simulación)"""
    return True

def get_player_hand_logic(player_id: int, game_id: int, db) -> Dict:
    """Obtener las cartas en la mano de un jugador"""
    try:
        # Obtener todas las cartas del jugador que no están descartadas
        player_cards = db.query(Card).filter(
            Card.player_id == player_id,
            Card.partida_id == game_id,
            Card.discarded == False
        ).all()
        
        return {
            "player_id": player_id,
            "game_id": game_id,
            "hand": [
                {
                    "card_id": card.card_id,
                    "card_type": card.card_type,
                    "description": card.description
                } for card in player_cards
            ]
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener la mano del jugador: {str(e)}"
        )

def discard_cards_logic(discard_data: Dict, db) -> Dict:
    """Descartar cartas de la mano de un jugador"""
    try:
        player_id = discard_data["player_id"]
        game_id = discard_data["game_id"]
        card_ids = discard_data["card_ids"]
        
        # Verificar que el jugador existe
        player = db.query(Player).filter(
            Player.player_id == player_id,
            Player.partida_id == game_id
        ).first()
        
        if not player:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Jugador no encontrado"
            )
        
        # Verificar que las cartas pertenecen al jugador y no están descartadas
        valid_cards = db.query(Card).filter(
            Card.card_id.in_(card_ids),
            Card.player_id == player_id,
            Card.partida_id == game_id,
            Card.discarded == False
        ).all()
        
        if len(valid_cards) != len(card_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Algunas cartas no son válidas para descartar"
            )
        
        # Marcar las cartas como descartadas
        discarded_cards_info = []
        for card in valid_cards:
            card.discarded = True
            discarded_cards_info.append({
                "card_id": card.card_id,
                "card_type": card.card_type,
                "description": card.description
            })
        
        db.commit()
        
        # Obtener la mano actualizada del jugador
        updated_hand = get_player_hand_logic(player_id, game_id, db)
        
        return {
            "player_id": player_id,
            "game_id": game_id,
            "discarded_cards": discarded_cards_info,
            "remaining_hand": updated_hand["hand"],
            "message": f"Se descartaron {len(discarded_cards_info)} cartas correctamente"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al descartar cartas: {str(e)}"
        )