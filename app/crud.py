from typing import List, Dict
from fastapi import HTTPException, status
from app.models import Game, Player, Card, Secret
from fastapi import HTTPException, status
from app.api.websocket.endpoints import manager

def get_all_games_logic() -> List[Dict]:
    """Obtener todas las partidas"""
    return True

def get_lobby_logic(game_id: int, db) -> Dict:
    """Obtener información del lobby de una partida"""
    try:
        # Obtener la partida
        game = db.query(Game).filter(Game.game_id == game_id).first()
        
        if not game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Partida no encontrada"
            )
        
        # Obtener todos los jugadores de la partida
        players = db.query(Player).filter(Player.game_id == game_id).all()
        
        # Construir la información de los jugadores
        players_info = []
        for player in players:
            players_info.append({
                "player_id": player.player_id,
                "name": player.name,
                "avatar": player.avatar,
                "is_host": player.player_id == game.host_id
            })
        
        return {
            "game_id": game.game_id,
            "state": game.state,
            "max_players": game.max_players,
            "min_players": game.min_players,
            "current_players": len(players),
            "host_id": game.host_id,
            "players": players_info
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener información del lobby: {str(e)}"
        )

def get_game_started_logic(game_id: int) -> Dict:
    """Obtener información de partida iniciada"""
    return True

def create_game_logic(game_data) -> Dict:
    """Crear una nueva partida"""
    # Guardar jugador si no existe
    return True

async def join_game_logic(game_id, player, ws_id, db) -> Dict:
    """Unirse a una partida existente"""
    try:
        
        db_player = Player(
            game_id=game_id,
            name=player.name,
            birthday=player.birthday,
            avatar=player.avatar,
            murderer=False
        )
        db.add(db_player)
        db.flush()
        db.commit()

        manager.set_game(ws_id, game_id)
        await manager.broadcast({
            "titulo": "jugador_entro_lobby",
            "datos": {
                "game_id": game_id,
                "player_count": db.query(Player).filter(Player.game_id == game_id).count(),
                "player_id": db_player.player_id,
                "player_name": db_player.name,
                "player_avatar": db_player.avatar,
                "player_birthday": db_player.birthday 
                
            }
        }, game_id)
        
        await manager.broadcast({
            "titulo": "jugador_entro_lista",
            "datos": {
                "game_id": game_id,
                "player_count": db.query(Player).filter(Player.game_id == game_id).count()
            }
        })
        
        return {
            "game_id": game_id,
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
            Card.game_id == game_id,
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