from typing import List, Dict
from urllib import request
from fastapi import HTTPException, status
from app.models import Game, Player, Card, Secret
from app.schemas import *
from app.api.websocket.endpoints import manager

async def get_all_games_logic(db) -> List[Dict]:
    """Obtener todas las partidas"""
    try:
        games = db.query(Game).all()
        game_list = [
            {
                "game_id": game.game_id,
                "cant_players": db.query(Player).filter(Player.game_id == game.game_id).count(),
                "state": game.state,
                "max_players": game.max_players,
                "min_players": game.min_players,
                "host_id": game.host_id
            }
            for game in games
        ]
        await manager.broadcast({"titulo": "partida_creada", "datos": game_list})
        return game_list
    
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener las partidas: {str(e)}"
        )
    finally:
        db.close()

def get_lobby_logic(game_id: int) -> Dict:
    """Obtener información del lobby"""
    return True

def get_game_started_logic(game_id: int) -> Dict:
    """Obtener información de partida iniciada"""
    return True

def create_game_logic(game, player, ws_id, db) -> Dict:
    """Crear una nueva partida"""
    try:
        db_game = Game(
            state="waiting",
            max_players=game.max_players,
            min_players=game.min_players,
            host_id=None
        )
        db.add(db_game)
        db.flush()
        
        db_player = Player(
            game_id=db_game.game_id,
            name=player.name,
            birthday=player.birthday,
            avatar=player.avatar,
            murderer=False
        )
        db.add(db_player)
        db.flush()
        db_game.host_id = db_player.player_id
        db.commit()

        manager.set_game(ws_id, db_game.game_id)
        
        return {
            "game_id": db_game.game_id,
            "max_players": db_game.max_players,
            "min_players": db_game.min_players,
            "state": db_game.state,
            "player_id": db_player.player_id,
            "player_name": db_player.name,
            "birthday": db_player.birthday,
            "avatar": db_player.avatar
        }
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al crear la partida: {str(e)}"
        )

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
        # Verificar si la partida existe
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Partida no encontrada"
            )
        
        # Verificar si el jugador existe
        player = db.query(Player).filter(Player.player_id == player_id).first()
        if not player:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Jugador no encontrado"
            )
        
        # Verificar si el jugador pertenece a la partida
        if player.game_id != game_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El jugador no pertenece a esta partida"
            )
        
        # Obtener todas las cartas del jugador que no están descartadas
        player_cards = db.query(Card).filter(
            Card.player_id == player_id,
            Card.game_id == game_id,
            Card.discarded == False
        ).all()
        
        discarded_cards = db.query(Card).filter(
            Card.player_id == player_id,
            Card.game_id == game_id,
            Card.discarded == True
        ).all()
        
        return {
            "player_id": player_id,
            "game_id": game_id,
            "hand": [
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "player_id": card.player_id,
                    "card_type": card.card_type,
                    "description": card.description,
                    "discarded": card.discarded  #  Faltaba este campo
                } for card in player_cards
            ],
            "discarded_cards": [
                {
                    "card_id": card.card_id,  #  Faltaba card_id aquí
                    "game_id": card.game_id,
                    "player_id": card.player_id,
                    "card_type": card.card_type,
                    "description": card.description,
                    "discarded": card.discarded  #  Faltaba este campo
                } for card in discarded_cards
            ]
        }
    except HTTPException:
        # Re-lanzar HTTPExceptions sin modificarlas
        raise
    except Exception as e:
        # Solo capturar excepciones genéricas, no HTTPExceptions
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
            Player.game_id == game_id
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
            Card.game_id == game_id,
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