from typing import List, Dict
from urllib import request
from fastapi import HTTPException, status
from app.models import Game, Player, Card, Secret
from app.api.websocket.endpoints import manager
from app.game.services import GameService

def get_all_games_logic(db) -> List[Dict]:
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
        return game_list
    
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener las partidas: {str(e)}"
        )
    finally:
        db.close()

        
def get_game_started_logic(game_id: int, db) -> Dict:
    """Obtener información detallada de una partida iniciada"""
    try:
        # Obtener la partida
        game = db.query(Game).filter(Game.game_id == game_id).first()
        
        if not game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Partida no encontrada"
            )
        
        if game.state != "in_progress":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La partida no está en curso"
            )
        
        # Obtener todos los jugadores de la partida
        players = db.query(Player).filter(Player.game_id == game_id).all()
        
        # Obtener el servicio de juego para contar cartas restantes
        game_service = GameService(db)
        remaining_cards = game_service.remaining_cards(game_id)
        
        # Obtener todas las cartas de la partida que están en mano de jugadores (no descartadas)
        player_cards = db.query(Card).filter(
            Card.game_id == game_id,
            Card.player_id.isnot(None),
            Card.discarded == False
        ).all()
        
        # Agrupar cartas por jugador
        cards_by_player = {}
        for card in player_cards:
            if card.player_id not in cards_by_player:
                cards_by_player[card.player_id] = []
            cards_by_player[card.player_id].append({
                "card_id": card.card_id,
                "game_id": card.game_id,
                "player_id": card.player_id,
                "card_type": card.card_type,
                "description": card.description,
                "discarded": card.discarded
            })
        
        # Construir información detallada de cada jugador
        players_info = []
        for player in players:
            player_cards_list = cards_by_player.get(player.player_id, [])
            hand_count = len(player_cards_list)
            
            players_info.append({
                "player_id": player.player_id,
                "name": player.name,
                "avatar": player.avatar,
                "birthday": player.birthday,
                "murderer": player.murderer,
                "accomplice": player.accomplice,
                "is_host": player.player_id == game.host_id,
                "hand_count": hand_count,
                "hand_cards": player_cards_list  # Cartas específicas
            })
        
        # Encontrar asesino y cómplice
        murderer = next((p for p in players if p.murderer), None)
        accomplice = next((p for p in players if p.accomplice), None)
        
        return {
            "game_id": game.game_id,
            "state": game.state,
            "current_turn_player_id": game.turn_player_id,
            "host_id": game.host_id,
            "murderer_player_id": murderer.player_id if murderer else None,
            "accomplice_player_id": accomplice.player_id if accomplice else None,
            "total_players": len(players),
            "players": players_info,
            "remaining_cards": remaining_cards
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener información de la partida: {str(e)}"
        )

def get_lobby_logic(game_id: int) -> Dict:
    """Obtener información del lobby"""
    return True


async def create_game_logic(game, player, ws_id, db) -> Dict:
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
        await manager.broadcast({
            "titulo": "partida_creada",
            "datos": {
                "game_id": db_game.game_id,
                "cant_players": db.query(Player).filter(Player.game_id == db_game.game_id).count(),
                "state": db_game.state,
                "max_players": db_game.max_players,
                "min_players": db_game.min_players,
                "host_id": db_game.host_id
            }
        })
        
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
