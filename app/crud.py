from typing import List, Dict
from urllib import request
from fastapi import HTTPException, status
from app.models import *
from fastapi.encoders import jsonable_encoder
from fastapi import HTTPException, status
from app.api.websocket.endpoints import manager
from app.schemas import *
from app.game.services import GameService
from app.player.services import PlayerService
from app.schemas import *
from datetime import date
import random

HAND_SIZE = 5

def get_all_games_logic(db) -> List[Dict]:
    """Obtener todas las partidas"""
    try:
        games = db.query(Game).filter(Game.state == "waiting").all()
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
        # Obtener todos los secretos de la partida que están en mano de jugadores
        player_secrets = db.query(Secret).filter(
            Secret.game_id == game_id,
            Secret.player_id.isnot(None)
        ).all()
        secrets_by_player = {}
        for secret in player_secrets:
            if secret.player_id not in secrets_by_player:
                secrets_by_player[secret.player_id] = []
            secrets_by_player[secret.player_id].append({
                "secret_id": secret.secret_id,
                "game_id": secret.game_id,
                "player_id": secret.player_id,
                "card_type": secret.card_type,
                "description": secret.description
            })
        
        # Construir información detallada de cada jugador
        players_info = []
        for player in players:
            player_cards_list = cards_by_player.get(player.player_id, [])
            player_secrets_list = secrets_by_player.get(player.player_id, [])
            
            hand_count = len(player_cards_list)
            
            
            players_info.append({
                "player_id": player.player_id,
                "game_id": player.game_id,
                "name": player.name,
                "avatar": player.avatar,
                "birthday": player.birthday,
                "murderer": player.murderer,
                "accomplice": player.accomplice,
                "is_host": player.player_id == game.host_id,
                "hand_count": hand_count,
                "hand_cards": player_cards_list,
                "hand_secrets": player_secrets_list
            })
        
        # Encontrar asesino y cómplice
        murderer = next((p for p in players if p.murderer), None)
        accomplice = next((p for p in players if p.accomplice), None)
        
        return {
            "game_id": game.game_id,
            "state": game.state,
            "current_turn_player_id": game.turn_player_id,
            "turn_order": get_turn_order(game.game_id, db),
            "host_id": game.host_id,
            "murderer_player_id": murderer.player_id if murderer else None,
            "accomplice_player_id": accomplice.player_id if accomplice else None,
            "total_players": len(players),
            "discarded_cards": [],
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

async def create_game_logic(game, player, ws_id, db) -> Dict:
    """Crear una nueva partida"""
    try:
        
        if game.max_players > 6 or game.min_players < 2 or game.max_players < game.min_players:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La cantidad de jugadores debe ser como máximo 6, la mínima 2, y la máxima debe ser mayor o igual a la mínima"
            )
        
        
        db_game = Game(
            state="waiting",
            max_players=game.max_players,
            min_players=game.min_players,
            host_id=None,
            turn_player_id=None
        )
        db.add(db_game)
        db.flush()
        
        db_player = Player(
            game_id=db_game.game_id,
            name=player.name,
            birthday=player.birthday,
            avatar=player.avatar,
            murderer=False,
            accomplice=False
        )
        db.add(db_player)
        db.flush()
        db_game.host_id = db_player.player_id
        db.commit()

        manager.set_game(ws_id, str(db_game.game_id))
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

async def join_game_logic(game_id, player, ws_id, db) -> Dict:
    """Unirse a una partida existente"""
    try:
        
        db_game = db.query(Game).filter(Game.game_id == game_id).first()
        if not db_game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Partida no encontrada"
            )

        current_players = db.query(Player).filter(Player.game_id == game_id).count()
        if current_players == db_game.max_players:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La partida ya tiene el máximo de jugadores"
            )
        
        db_player = Player(
            game_id=game_id,
            name=player.name,
            birthday=player.birthday,
            avatar=player.avatar,
            murderer=False,
            accomplice=False
        )
        db.add(db_player)
        db.flush()
        db.commit()

        manager.set_game(ws_id, str(game_id))
        state_value = db.query(Game.state).filter(Game.game_id == game_id).scalar()
        player_count = db.query(Player).filter(Player.game_id == game_id).count()
        player_birthday = db_player.birthday.isoformat() if db_player.birthday else None

        # Broadcast solo a los WS de esa partida (game_id debe ser str)
        await manager.broadcast({
            "titulo": "jugador_entro_lobby",
            "datos": {
                "game_id": game_id,
                "state": state_value,
                "player_count": player_count,
                "player_id": db_player.player_id,
                "player_name": db_player.name,
                "player_avatar": db_player.avatar,
                "player_birthday": player_birthday,
            }
        }, str(game_id))

        # Broadcast global (lista de partidas)
        await manager.broadcast({
            "titulo": "jugador_entro_lista",
            "datos": {
                "game_id": game_id,
                "player_count": player_count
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
            detail=f"Error al unirse a la partida: {str(e)}"
        )

async def init_game_logic(game_id: int, db) -> Dict:
    """Iniciar una partida existente"""
    try:
        db_game = db.query(Game).filter(Game.game_id == game_id).first()
        if not db_game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        
        player_count = db.query(Player).filter(Player.game_id == game_id).count()
        if player_count < db_game.min_players:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Se requieren al menos {db_game.min_players} jugadores para iniciar la partida"
            )

        # Ordenar jugadores por cercanía a la fecha 15 de septiembre (no importa el año)
        db_players = db.query(Player).filter(Player.game_id == game_id).all()
        target_month = 9
        target_day = 15

        def days_to_target(birthday):
            month = birthday.month
            day = birthday.day
            # Calcular diferencia en días al 15/9 en el mismo año
            bdate = date(2000, month, day)
            target_date = date(2000, target_month, target_day)
            delta = (bdate - target_date).days
            # Si es negativo, sumar 365 para ir al siguiente año
            if delta < 0:
                delta += 365
            return delta

        players_sorted = sorted(db_players, key=lambda p: days_to_target(p.birthday))
        order = [p.player_id for p in players_sorted]

        # Guardar el jugador con el primer turno
        db.query(Turn).filter(Turn.game_id == game_id).delete(synchronize_session=False)
        for idx, player_id in enumerate(order):
            db.add(Turn(
                game_id=game_id,
                player_id=player_id,
                turn_number=idx + 1  # Empieza en 1
            ))
        db.commit()

        db_game.state = "in_progress"
        db_game.turn_player_id = order[0]
        db.commit()
        
        # Definir asesino y cómplice
        murderer_player = random.choice(db_players)
        murderer_player.murderer = True
        db.commit()
        
        if db.query(Player).filter(Player.game_id == game_id).count() >= 5:
            non_murderers = [p for p in db_players if not p.murderer]
            accomplice_player = random.choice(non_murderers)
            accomplice_player.accomplice = True
            db.commit()

        # crear cartas de la partida
        create_deck_for_game(game_id, db)
        create_secrets_for_game(game_id, db)

        # repartir 6 cartas a cada jugador
        deal_cards_logic(game_id, db)
        
        # Obtener todas las cartas regulares que no están en mano ni descartadas
        regular_cards = db.query(Card).filter(
            Card.game_id == game_id,
            Card.player_id.is_(None),
            Card.discarded.is_(False)
        ).all()
        
        # Construir mazo en tabla Deck con orden aleatorio único
        # Limpia cualquier mazo previo del mismo game (idempotente)
        db.query(Deck).filter(Deck.game_id == game_id).delete(synchronize_session=False)

        total = len(regular_cards)
        if total > 0:
            # Separar la única 'murderer_escapes' para ubicarla al final
            escape_card = next((c for c in regular_cards if c.card_type == "murderer_escapes"), None)
            others = [c for c in regular_cards if c is not escape_card]

            # Posiciones para las demás: 1..len(others), barajadas
            posiciones_otros = list(range(1, len(others) + 1))
            random.shuffle(posiciones_otros)

            deck_rows = [
                Deck(
                    game_id=game_id,
                    card_id=card.card_id,
                    position_regular=pos,
                    discarded=False
                )
                for card, pos in zip(others, posiciones_otros)
            ]

            # Poner 'murderer_escapes' última (position = total)
            if escape_card:
                deck_rows.append(
                    Deck(
                        game_id=game_id,
                        card_id=escape_card.card_id,
                        position_regular=total,
                        discarded=False
                    )
                )

            db.add_all(deck_rows)
            db.commit()

        
        # mandar por ws a la lista de partidas que la partida ha comenzado
        await manager.broadcast({
            "titulo": "partida_empieza",
            "datos": {
                "game_id": game_id,
                "state": db_game.state
            }
        })
        
        # mandar todo al front
        return {
            "game_id": game_id,
            "state": db_game.state
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al iniciar la partida: {str(e)}"
        )

def get_player_hand_logic(player_id: int, game_id: int, db) -> Dict:
    """Obtener las cartas en la mano de un jugador"""
    try:
        # Obtener todas las cartas del jugador que no están descartadas
        player_cards = db.query(Card).filter(
            Card.player_id == player_id,
            Card.game_id == game_id,
            Card.discarded == False
        ).all()
        
        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None)
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )
        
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
                    "discarded": card.discarded
                } for card in player_cards
            ],
            "discarded_cards": [
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "player_id": card.player_id,
                    "card_type": card.card_type,
                    "description": card.description,
                    "discarded": card.discarded
                } for card in discarded_cards
            ]
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener la mano del jugador: {str(e)}"
        )

async def discard_cards_logic(discard_data: Dict, db) -> Dict:
    """Descartar cartas de la mano de un jugador y registrar el descarte en Deck"""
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
        for card in valid_cards:
            card.discarded = True
            card.player_id = None  # Quitar de la mano del jugador

        # Guardar los descartes en Deck (antes del commit)
        # Buscar la siguiente posición libre en Deck para descartes
        max_pos = db.query(Deck.position_discard).filter(
            Deck.game_id == game_id
        ).order_by(Deck.position_discard.desc()).first()
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        for card in valid_cards:
            # Crear entrada en Deck para el descarte
            deck_entry = Deck(
                game_id=game_id,
                card_id=card.card_id,
                position_regular=None,  # Ignorado
                position_discard=next_pos,
                discarded=True
            )
            db.add(deck_entry)
            next_pos += 1

        db.commit()

        # Obtener la mano actualizada del jugador
        updated_hand = get_player_hand_logic(player_id, game_id, db)

        # Obtener todas las cartas descartadas del jugador desde la base de datos
        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None)
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "player_id": card.player_id,
                "card_type": card.card_type,
                "description": card.description,
                "discarded": card.discarded
            }
            for card in discarded_cards
        ]

        await manager.broadcast({
            "titulo": "jugador_descarta",
            "datos": {
                "player_id": player_id,
                "game_id": game_id,
                "discarded_cards": discarded_cards_serializable,
                "remaining_hand": updated_hand["hand"],
                "message": f"Se descartaron {len(discarded_cards_serializable)} cartas correctamente"
            }
        }, str(game_id))

        return {
            "player_id": player_id,
            "game_id": game_id,
            "discarded_cards": discarded_cards_serializable,
            "remaining_hand": updated_hand["hand"],
            "message": f"Se descartaron {len(discarded_cards_serializable)} cartas correctamente"
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al descartar cartas: {str(e)}"
        )

async def next_turn_logic(game_id: int, db) -> Dict:
    """Pasa el turno al siguiente jugador según TURN_ORDER y devuelve el nuevo jugador con el turno"""
    # Obtener el juego
    game = db.query(Game).filter(Game.game_id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    # Obtener el orden de turnos
    turn_order = get_turn_order(game_id, db)
    if not turn_order or len(turn_order) == 0:
        raise HTTPException(status_code=400, detail="No hay orden de turnos definido para esta partida")

    # Buscar el índice del jugador actual
    try:
        idx = turn_order.index(game.turn_player_id)
    except ValueError:
        idx = 0  # Si no está, empieza por el primero

    # Calcular el siguiente jugador
    next_idx = (idx + 1) % len(turn_order)
    next_player_id = turn_order[next_idx]

    # Actualizar el turno en la base de datos
    game.turn_player_id = next_player_id
    db.commit()

    await manager.broadcast({
        "titulo": "cambio_de_turno",
        "datos": {
            "game_id": game_id,
            "new_turn_player_id": next_player_id
        }
    }, str(game_id))

    # Devolver el nuevo jugador con el turno
    return {
        "game_id": game_id,
        "new_turn_player_id": next_player_id
    }
        
async def robar_logic(game_id: str, player_id: str, db) -> dict:
    """Robar carta(s) desde el mazo persistido en Deck"""
    try:
        game_service = GameService(db)
        player_service = PlayerService(db)

        game_id_int = int(game_id)
        player_id_int = int(player_id)

        # Cuántas necesita para llegar a HAND_SIZE
        amount = 6 - player_service.player_hand_count(game_id_int, player_id_int)
        if amount <= 0:
            raise HTTPException(status_code=400, detail="No puedes robar cartas si ya tienes 6 o más cartas en la mano")

        # Query base
    
        query = (
            db.query(Deck, Card)
            .join(Card, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id_int,
                Deck.discarded.is_(False),
                Card.game_id == game_id_int,
                Card.player_id.is_(None),
                Card.discarded.is_(False),
                Card.card_type != "murderer_escapes"
            )
            .order_by(Deck.position_regular.asc())
            .limit(amount)
        )

        # Evitar FOR UPDATE en SQLite
        try:
            if db.bind and db.bind.dialect.name != "sqlite":
                query = query.with_for_update()
        except Exception:
            pass

        # Cartas restantes en mazo (Deck no descartado)
        remaining = game_service.remaining_cards(game_id_int)

        # Si quedan 1 o menos, finalizar partida y anunciar ganadores
        if remaining-1 <= 1:
            game = db.query(Game).filter(Game.game_id == game_id_int).first()
            if game:
                game.state = "finished"
                db.commit()

                murderer_player = (
                    db.query(Player)
                    .filter(Player.game_id == game_id_int, Player.murderer.is_(True))
                    .first()
                )
                accomplice_player = (
                    db.query(Player)
                    .filter(Player.game_id == game_id_int, Player.accomplice.is_(True))
                    .first()
                )

                end_payload = {
                    "titulo": "partida_termino",
                    "datos": {
                        "game_id": game_id_int,
                        "state": game.state,
                        "winner_murderer": murderer_player.player_id if murderer_player else None,
                        "winner_accomplice": accomplice_player.player_id if accomplice_player else None
                    }
                }
                await manager.broadcast(jsonable_encoder(end_payload), str(game_id_int))

                return {
                    "game_id": game_id_int,
                    "state": game.state,
                    "winner_murderer": murderer_player and murderer_player.player_id,
                    "winner_accomplice": accomplice_player and accomplice_player.player_id,
                }
                
        rows = query.all()
        
        # Asignar al jugador y sacar del mazo
        for deck_row, card in rows:
            card.player_id = player_id_int
            deck_row.taken = True
            deck_row.position_regular = None
        db.flush()

        # Mano completa del jugador (no descartadas)
        hand_cards = db.query(Card).filter(
            Card.game_id == game_id_int,
            Card.player_id == player_id_int,
            Card.discarded.is_(False)
        ).all()

        new_player_hand_payload = [
            {
                "card_id": c.card_id,
                "game_id": c.game_id,
                "player_id": c.player_id,
                "card_type": c.card_type,
                "description": c.description,
                "discarded": c.discarded
            } for c in hand_cards
        ]

        ws_payload = {
            "titulo": "jugador_repone",
            "datos": {
                "game_id": game_id_int,
                "player_id": player_id_int,
                "new_player_hand": new_player_hand_payload,
                "remaining": remaining
            }
        }
        await manager.broadcast(jsonable_encoder(ws_payload), str(game_id_int))

        db.commit()
        return {
            "game_id": game_id_int,
            "player_id": player_id_int,
            "new_player_hand": new_player_hand_payload,
            "remaining": remaining
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al robar cartas: {str(e)}")

# En app/crud.py - Agregar al final del archivo

async def play_card_logic(play_data: Dict, db) -> Dict:
    """
    Gestor de eventos para jugar cartas.
    Determina qué acción tomar según la descripción de la carta.
    """
    try:
        player_id = play_data["player_id"]
        game_id = play_data["game_id"]
        card_id = play_data["card_id"]

        # Verificar que la carta existe y pertenece al jugador
        card = db.query(Card).filter(
            Card.card_id == card_id,
            Card.player_id == player_id,
            Card.game_id == game_id,
            Card.discarded == False
        ).first()

        if not card:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carta no encontrada o no está en tu mano"
            )

        # Verificar que es el turno del jugador
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Partida no encontrada"
            )

        if game.turn_player_id != player_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No es tu turno"
            )

        # Gestor de eventos - Determinar qué función ejecutar según la descripción
        event_handlers = {
            # Detective cards
            "14": play_harley_quin_wildcard,
            "15": play_adriane_oliver,
            "8": play_miss_marple,
            "10": play_parker_pyne,
            "12": play_tommy_beresford,
            "11": play_lady_eileen_brent,
            "13": play_tuppence_beresford,
            "7": play_hercule_poirot,
            "9": play_mr_satterthwaite,
            
            # Event cards
            "23": play_delay_murderer_escape,
            "25": play_point_your_suspicions,
            "19": play_dead_card_folly,
            "18": play_another_victim,
            "20": play_look_into_ashes,
            "21": play_card_trade,
            "22": play_and_then_there_was_one_more,
            "24": play_early_train_to_paddington,
            "17": play_cards_off_the_table,
            
            # Devious cards
            "27": play_social_faux_pas,
            "26": play_blackmailed,
            
            # Not so fast cards
            "16": play_not_so_fast,
            
            # Murderer escapes
            "2": play_murderer_escapes
        }

        # Obtener el handler según la descripción
        handler = event_handlers.get(card.description)
        
        if not handler:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evento no encontrado para la carta con descripción: {card.description}"
            )

        # Ejecutar el evento específico
        result = await handler(player_id, game_id, card_id, db)

        # Marcar la carta como descartada después de jugarla
        card.discarded = True
        card.player_id = None
        
        # Registrar en Deck como descartada
        max_pos = db.query(Deck.position_discard).filter(
            Deck.game_id == game_id
        ).order_by(Deck.position_discard.desc()).first()
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        deck_entry = Deck(
            game_id=game_id,
            card_id=card_id,
            position_regular=None,
            position_discard=next_pos,
            discarded=True
        )
        db.add(deck_entry)
        db.commit()

        # Broadcast del evento a todos los jugadores de la partida
        await manager.broadcast({
            "titulo": "carta_jugada",
            "datos": {
                "player_id": player_id,
                "game_id": game_id,
                "card_id": card_id,
                "card_description": card.description,
                "event_executed": result.get("event_name", handler.__name__),
                "message": result.get("message", "Carta jugada exitosamente"),
                "additional_data": result.get("additional_data", {})
            }
        }, str(game_id))

        return {
            "message": result.get("message", "Carta jugada exitosamente"),
            "event_executed": result.get("event_name", handler.__name__),
            "game_id": game_id,
            "player_id": player_id,
            "additional_data": result.get("additional_data", {})
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al jugar la carta: {str(e)}"
        )

# =============================================================================
# IMPLEMENTACIONES DE EVENTOS ESPECÍFICOS
# =============================================================================

async def play_harley_quin_wildcard(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """Harley Quin Wildcard - Permite robar 2 cartas adicionales"""
    # Lógica específica para esta carta
    game_service = GameService(db)
    
    # Robar 2 cartas adicionales
    stolen_cards = game_service.give_normal_card(game_id, player_id, 2)
    
    return {
        "event_name": "harley_quin_wildcard",
        "message": "¡Harley Quin Wildcard! Robas 2 cartas adicionales",
        "additional_data": {
            "stolen_cards_count": len(stolen_cards),
            "stolen_cards": [{"card_id": c.card_id, "description": c.description} for c in stolen_cards]
        }
    }

async def play_adriane_oliver(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """Adriane Oliver - Ver una carta aleatoria de otro jugador"""
    # Obtener todos los jugadores excepto el actual
    other_players = db.query(Player).filter(
        Player.game_id == game_id,
        Player.player_id != player_id
    ).all()
    
    if not other_players:
        return {
            "event_name": "adriane_oliver",
            "message": "No hay otros jugadores para espiar",
            "additional_data": {}
        }
    
    # Seleccionar un jugador aleatorio
    import random
    target_player = random.choice(other_players)
    
    # Obtener una carta aleatoria de su mano
    target_cards = db.query(Card).filter(
        Card.game_id == game_id,
        Card.player_id == target_player.player_id,
        Card.discarded == False
    ).all()
    
    if not target_cards:
        return {
            "event_name": "adriane_oliver",
            "message": f"El jugador {target_player.name} no tiene cartas en la mano",
            "additional_data": {}
        }
    
    seen_card = random.choice(target_cards)
    
    return {
        "event_name": "adriane_oliver",
        "message": f"Espias una carta de {target_player.name}",
        "additional_data": {
            "target_player_id": target_player.player_id,
            "target_player_name": target_player.name,
            "seen_card_description": seen_card.description,
            "seen_card_type": seen_card.card_type
        }
    }

async def play_miss_marple(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """Miss Marple - Ver las cartas descartadas recientemente"""
    # Obtener las últimas 3 cartas descartadas
    recent_discards = db.query(Card).join(Deck).filter(
        Deck.game_id == game_id,
        Deck.discarded == True
    ).order_by(Deck.position_discard.desc()).limit(3).all()
    
    return {
        "event_name": "miss_marple",
        "message": "Revisas las cartas descartadas recientemente",
        "additional_data": {
            "recent_discards": [
                {"card_id": c.card_id, "description": c.description, "card_type": c.card_type}
                for c in recent_discards
            ]
        }
    }

async def play_not_so_fast(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """Not So Fast - Cancela el efecto de una carta jugada por otro jugador"""
    # Esta carta generalmente se juega como reacción a otra carta
    # La lógica específica dependerá de cuándo y cómo se active
    return {
        "event_name": "not_so_fast",
        "message": "¡Not So Fast! Cancelas el efecto de una carta",
        "additional_data": {
            "cancelled": True
        }
    }

async def play_murderer_escapes(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """Murderer Escapes - El asesino gana inmediatamente si es jugado por él"""
    player = db.query(Player).filter(
        Player.player_id == player_id,
        Player.game_id == game_id
    ).first()
    
    if player and player.murderer:
        # El asesino gana la partida
        game = db.query(Game).filter(Game.game_id == game_id).first()
        game.state = "finished"
        db.commit()
        
        return {
            "event_name": "murderer_escapes",
            "message": "¡El asesino escapa! La partida ha terminado",
            "additional_data": {
                "winner": "murderer",
                "winner_player_id": player_id
            }
        }
    else:
        return {
            "event_name": "murderer_escapes",
            "message": "Juegas Murderer Escapes, pero no eres el asesino",
            "additional_data": {
                "effective": False
            }
        }

# =============================================================================
# STUB FUNCTIONS PARA LOS DEMÁS EVENTOS (implementar según necesidades)
# =============================================================================

async def play_parker_pyne(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "parker_pyne", "message": "Parker Pyne - Por implementar"}

async def play_tommy_beresford(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "tommy_beresford", "message": "Tommy Beresford - Por implementar"}

async def play_lady_eileen_brent(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "lady_eileen_brent", "message": "Lady Eileen Brent - Por implementar"}

async def play_tuppence_beresford(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "tuppence_beresford", "message": "Tuppence Beresford - Por implementar"}

async def play_hercule_poirot(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "hercule_poirot", "message": "Hercule Poirot - Por implementar"}

async def play_mr_satterthwaite(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "mr_satterthwaite", "message": "Mr Satterthwaite - Por implementar"}

async def play_delay_murderer_escape(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "delay_murderer_escape", "message": "Delay Murderer Escape - Por implementar"}

async def play_point_your_suspicions(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "point_your_suspicions", "message": "Point Your Suspicions - Por implementar"}

async def play_dead_card_folly(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "dead_card_folly", "message": "Dead Card Folly - Por implementar"}

async def play_another_victim(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "another_victim", "message": "Another Victim - Por implementar"}

async def play_look_into_ashes(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "look_into_ashes", "message": "Look Into Ashes - Por implementar"}

async def play_card_trade(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "card_trade", "message": "Card Trade - Por implementar"}

async def play_and_then_there_was_one_more(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "and_then_there_was_one_more", "message": "And Then There Was One More - Por implementar"}

async def play_early_train_to_paddington(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "early_train_to_paddington", "message": "Early Train To Paddington - Por implementar"}

async def play_cards_off_the_table(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "cards_off_the_table", "message": "Cards Off The Table - Por implementar"}

async def play_social_faux_pas(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "social_faux_pas", "message": "Social Faux Pas - Por implementar"}

async def play_blackmailed(player_id: int, game_id: int, card_id: int, db) -> Dict:
    return {"event_name": "blackmailed", "message": "Blackmailed - Por implementar"}
# Funciones auxiliares
def create_secrets_for_game(game_id: int, db) -> None:
    
    secrets: list[Secret] = []
    
    secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"3",
                revealed=False
            ))
    
    player_count = db.query(Player).filter(Player.game_id == game_id).count()
    if player_count == 2:
        for i in range(5):
            secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"6",
                revealed=False
            ))
    elif player_count == 3:
        for i in range(8):
            secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"6",
                revealed=False
            ))
    elif player_count == 4:
        for i in range(11):
            secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"6",
                revealed=False
            ))
    elif player_count == 5:
        for i in range(13):
            secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"6",
                revealed=False
            ))
        secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"4",
                revealed=False
            ))
    else:
        for i in range(16):
            secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"6",
                revealed=False
            ))
        secrets.append(Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"4",
                revealed=False
            ))
        
    db.add_all(secrets)
    db.commit()
        
def create_deck_for_game(game_id: int, db) -> None:
    """
    Crea el mazo inicial:
      - 25 detectives (se repiten)
      - 22 event
      - 4 devious
      - 10 not_so_fast
      - 1 murderer_escapes
    Es idempotente: si ya hay cartas del game, no hace nada.
    """
    # Evitar duplicados si ya existe alguna carta del game
    if db.query(Card).filter(Card.game_id == game_id).limit(1).first():
        return

    cards: list[Card] = []

    # 25 detectives (repetidos)
    # Harley Quin Wildcard 4
    for i in range(4):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"14",
            discarded=False
        ))
    # Adriane Oliver 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"15",
            discarded=False
        ))
    # Miss Marple 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"8",
            discarded=False
        ))
    # Parker Pyne 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"10",
            discarded=False
        ))
    # Tommy Beresford 2
    for i in range(2):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"12",
            discarded=False
        ))
    # Lady Eileen "Bundle" Brent 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"11",
            discarded=False
        ))
    # Tuppence Beresford 2
    for i in range(2):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"13",
            discarded=False
        ))
    # Hercule Poirot 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"7",
            discarded=False
        ))
    # Mr Satterthwaite 2
    for i in range(2):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="detective",
            description=f"9",
            discarded=False
        ))


    # 22 eventos
    # Delay the murderer's espace! 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"23",
            discarded=False
        ))
    # Point your suspicions 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"25",
            discarded=False
        ))
    # Dead card folly 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"19",
            discarded=False
        ))
    # Another Victim 2
    for i in range(2):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"18",
            discarded=False
        ))
    # Look into the ashes 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"20",
            discarded=False
        ))
    # Card trade 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"21",
            discarded=False
        ))
    # And then there was one more... 2
    for i in range(2):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"22",
            discarded=False
        ))
    # Early train to paddington 2
    for i in range(2):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"24",
            discarded=False
        ))
    # Cards off the table 1
    cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"17",
            discarded=False
        ))


    # 4 devious
    # Social Faux Pas 3
    for i in range(3):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="devious",
            description=f"27",
            discarded=False
        ))
    # Blackmailed 1
    cards.append(Card(
        game_id=game_id,
        player_id=None,
        card_type="devious",
        description=f"26",
        discarded=False
    ))


    # 10 not so fast
    for i in range(10):
        cards.append(Card(
            game_id=game_id,
            player_id=None,
            card_type="not_so_fast",
            description="16",
            discarded=False
        ))


    # 1 murderer escapes
    cards.append(Card(
        game_id=game_id,
        player_id=None,
        card_type="murderer_escapes",
        description="2",
        discarded=False
    ))

    db.add_all(cards)
    db.commit()
        
def deal_cards_logic(game_id: int, db) -> None:
    """Repartir las 6 cartas iniciales a todos los jugadores al iniciar la partida"""
    try:
        
        game_service = GameService(db)
        
        # obtiene todos los jugadores de la db
        players = db.query(Player).filter(Player.game_id == game_id).all()
        
        # Repartir 6 cartas a cada jugador
        for player in players:
            game_service.give_normal_card(game_id, player.player_id, HAND_SIZE)
            game_service.give_secrets(game_id, player.player_id, 3)
        
        # Commit de los cambios
        db.commit()
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al repartir cartas: {str(e)}"
        )

def get_turn_order(game_id: int, db) -> list[int]:
    """Devuelve la lista de player_id en el orden de turnos para una partida"""
    turn_rows = db.query(Turn).filter(Turn.game_id == game_id).order_by(Turn.turn_number.asc()).all()
    return [row.player_id for row in turn_rows]