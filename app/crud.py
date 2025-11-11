from sqlalchemy.orm import Session
from typing import List, Dict, Any
from urllib import request
from fastapi import HTTPException, status
from app.models import *
from fastapi.encoders import jsonable_encoder
from fastapi import HTTPException, status
from app.api.websocket.manager import manager
from app.schemas import *
from app.game.services import GameService
from app.player.services import PlayerService
from app.schemas import *
from datetime import date
from app.game.card_selection import CardSelectionService
from typing import List, Dict, Any
from app.database import SessionLocal
import random
import asyncio

HAND_SIZE = 5
DETECTIVE_REQUIRED = {
    "7": 3,  # Hercule Poirot
    "8": 3,  # Miss Marple
    "9": 2,  # Mr Satterthwaite
    "10": 2,  # Parker Pyne
    "11": 2,  # Lady Eileen Brent
    "12": 2,  # Tommy Beresford
    "13": 2,  # Tuppence Beresford
    "12_13": 2,  # Tommy & Tuppence (si se implementa como set conjunto)
    "14": None,  # Harley Quin Wildcard (no set propio)
    "15": None,  # Ariadne Oliver (no set propio)
}

# Estado en memoria para la votación de "Point Your Suspicions"
POINT_VOTE_STATE: Dict[int, Dict[str, Any]] = {}
BLACKMAILED_STATE: Dict[int, Dict[str, Any]] = {}
TURN_TIMER_SECONDS = 60
TURN_TIMERS: Dict[int, Dict[str, Any]] = {}
TURN_EPOCH: Dict[int, int] = {}
TURN_LOCKS: Dict[int, asyncio.Lock] = {}
EVENT_REMAINING_AT_START: Dict[int, int] = {}

def get_all_games_logic(db) -> List[Dict]:
    """Obtener todas las partidas"""
    try:
        games = db.query(Game).filter(Game.state == "waiting").all()
        game_list = [
            {
                "game_id": game.game_id,
                "cant_players": db.query(Player)
                .filter(Player.game_id == game.game_id)
                .count(),
                "state": game.state,
                "max_players": game.max_players,
                "min_players": game.min_players,
                "host_id": game.host_id,
            }
            for game in games
        ]
        return game_list

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener las partidas: {str(e)}",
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
                status_code=status.HTTP_404_NOT_FOUND, detail="Partida no encontrada"
            )

        if game.state != "in_progress":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La partida no está en curso",
            )

        # Obtener todos los jugadores de la partida
        players = db.query(Player).filter(Player.game_id == game_id).all()

        # Obtener el servicio de juego para contar cartas restantes
        game_service = GameService(db)
        remaining_cards = game_service.remaining_cards(game_id)

        # Obtener todas las cartas de la partida que están en mano de jugadores (no descartadas)
        player_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id.isnot(None),
                Card.discarded == False,
            )
            .all()
        )

        # Agrupar cartas por jugador
        cards_by_player = {}
        for card in player_cards:
            if card.player_id not in cards_by_player:
                cards_by_player[card.player_id] = []
            cards_by_player[card.player_id].append(
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "player_id": card.player_id,
                    "card_type": card.card_type,
                    "description": card.description,
                    "discarded": card.discarded,
                }
            )
        # Obtener todos los secretos de la partida que están en mano de jugadores
        player_secrets = (
            db.query(Secret)
            .filter(Secret.game_id == game_id, Secret.player_id.isnot(None))
            .all()
        )
        secrets_by_player = {}
        for secret in player_secrets:
            if secret.player_id not in secrets_by_player:
                secrets_by_player[secret.player_id] = []
            secrets_by_player[secret.player_id].append(
                {
                    "secret_id": secret.secret_id,
                    "game_id": secret.game_id,
                    "player_id": secret.player_id,
                    "card_type": secret.card_type,
                    "description": secret.description,
                }
            )

        # Construir información detallada de cada jugador
        players_info = []
        for player in players:
            player_cards_list = cards_by_player.get(player.player_id, [])
            player_secrets_list = secrets_by_player.get(player.player_id, [])

            hand_count = len(player_cards_list)

            players_info.append(
                {
                    "player_id": player.player_id,
                    "game_id": player.game_id,
                    "name": player.name,
                    "avatar": player.avatar,
                    "birthday": player.birthday,
                    "murderer": player.murderer,
                    "accomplice": player.accomplice,
                    "is_host": player.player_id == game.host_id,
                    "social_disgrace": player.social_disgrace,
                    "hand_count": hand_count,
                    "hand_cards": player_cards_list,
                    "hand_secrets": player_secrets_list,
                }
            )

        # Encontrar asesino y cómplice
        murderer = next((p for p in players if p.murderer), None)
        accomplice = next((p for p in players if p.accomplice), None)

        # Recolectar todos los sets de la partida, agrupados por jugador,
        # con las cartas (descripciones) que pertenecen a cada set.
        # Estructura final: sets_by_player = { player_id: [ { set_id, status, player_id, cards: [ {card_id, description, card_type} ] } ] }
        sets_by_player: Dict[int, list] = {}
        try:
            # 1) Leer todos los sets del juego
            all_sets = (
                db.query(Sets)
                .filter(Sets.game_id == game_id)
                .all()
            )

            # 2) Mapear sets básicos por id y por jugador
            sets_map: Dict[int, Dict[str, Any]] = {}
            for s in all_sets:
                sets_map[s.set_id] = {
                    "set_id": s.set_id,
                    "player_id": s.player_id,
                    "status": getattr(s, "status", None),
                    "cards": [],
                }
                if s.player_id is not None:
                    sets_by_player.setdefault(s.player_id, []).append(sets_map[s.set_id])

            if sets_map:
                # 3) Leer todas las cartas de los sets y unir con Card para obtener descripción
                set_ids = list(sets_map.keys())
                rows = (
                    db.query(SetCards, Card)
                    .join(Card, Card.card_id == SetCards.card_id)
                    .filter(SetCards.game_id == game_id, SetCards.set_id.in_(set_ids))
                    .all()
                )
                for sc, c in rows:
                    entry = {
                        "card_id": c.card_id,
                        "description": c.description,
                        "card_type": c.card_type,
                    }
                    if sc.set_id in sets_map:
                        sets_map[sc.set_id]["cards"].append(entry)
        except Exception:
            # En caso de cualquier problema, no bloquear la respuesta principal
            sets_by_player = {}

        # Leer draft ya creado (si existe) y devolverlo al front
        draft_cards: list[dict] = []
        try:
            draft_rows = (
                db.query(Deck, Card)
                .join(Card, Card.card_id == Deck.card_id)
                .filter(
                    Deck.game_id == game_id,
                    Deck.draft.is_(True),
                    Deck.position_draft.isnot(None),
                    Deck.discarded.is_(False),
                )
                .order_by(Deck.position_draft.asc())
                .all()
            )
            draft_cards = [
                {
                    "card_id": c.card_id,
                    "description": c.description,
                    "card_type": c.card_type,
                }
                for d, c in draft_rows
            ]
        except Exception:
            draft_cards = []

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
            "remaining_cards": remaining_cards,
            "draft_cards": draft_cards,
            "sets_by_player": sets_by_player,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener información de la partida: {str(e)}",
        )

def get_lobby_logic(game_id: int, db) -> Dict:
    """Obtener información del lobby de una partida"""
    try:
        # Obtener la partida
        game = db.query(Game).filter(Game.game_id == game_id).first()

        if not game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Partida no encontrada"
            )

        # Obtener todos los jugadores de la partida
        players = db.query(Player).filter(Player.game_id == game_id).all()

        # Construir la información de los jugadores
        players_info = []
        for player in players:
            players_info.append(
                {
                    "player_id": player.player_id,
                    "name": player.name,
                    "avatar": player.avatar,
                    "is_host": player.player_id == game.host_id,
                }
            )

        return {
            "game_id": game.game_id,
            "state": game.state,
            "max_players": game.max_players,
            "min_players": game.min_players,
            "current_players": len(players),
            "host_id": game.host_id,
            "players": players_info,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener información del lobby: {str(e)}",
        )

async def create_game_logic(game, player, ws_id, db) -> Dict:
    """Crear una nueva partida"""
    try:
        if (
            game.max_players > 6
            or game.min_players < 2
            or game.max_players < game.min_players
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La cantidad de jugadores debe ser como máximo 6, la mínima 2, y la máxima debe ser mayor o igual a la mínima",
            )

        db_game = Game(
            state="waiting",
            max_players=game.max_players,
            min_players=game.min_players,
            host_id=None,
            turn_player_id=None,
        )
        db.add(db_game)
        db.flush()

        db_player = Player(
            game_id=db_game.game_id,
            name=player.name,
            birthday=player.birthday,
            avatar=player.avatar,
            murderer=False,
            accomplice=False,
            social_disgrace=False,
        )
        db.add(db_player)
        db.flush()
        db_game.host_id = db_player.player_id
        db.commit()

        manager.set_game(ws_id, str(db_game.game_id))
        await manager.broadcast(
            {
                "titulo": "partida_creada",
                "datos": {
                    "game_id": db_game.game_id,
                    "cant_players": db.query(Player)
                    .filter(Player.game_id == db_game.game_id)
                    .count(),
                    "state": db_game.state,
                    "max_players": db_game.max_players,
                    "min_players": db_game.min_players,
                    "host_id": db_game.host_id,
                },
            }
        )

        return {
            "game_id": db_game.game_id,
            "max_players": db_game.max_players,
            "min_players": db_game.min_players,
            "state": db_game.state,
            "player_id": db_player.player_id,
            "player_name": db_player.name,
            "birthday": db_player.birthday,
            "avatar": db_player.avatar,
            "social_disgrace": db_player.social_disgrace,
        }

    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al crear la partida: {str(e)}",
        )

async def join_game_logic(game_id, player, ws_id, db) -> Dict:
    """Unirse a una partida existente"""
    try:
        db_game = db.query(Game).filter(Game.game_id == game_id).first()
        if not db_game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Partida no encontrada"
            )

        current_players = db.query(Player).filter(Player.game_id == game_id).count()
        if current_players == db_game.max_players:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La partida ya tiene el máximo de jugadores",
            )

        db_player = Player(
            game_id=game_id,
            name=player.name,
            birthday=player.birthday,
            avatar=player.avatar,
            murderer=False,
            accomplice=False,
            social_disgrace=False,
        )
        db.add(db_player)
        db.flush()
        db.commit()

        manager.set_game(ws_id, str(game_id))
        state_value = db.query(Game.state).filter(Game.game_id == game_id).scalar()
        player_count = db.query(Player).filter(Player.game_id == game_id).count()
        player_birthday = db_player.birthday.isoformat() if db_player.birthday else None

        # Broadcast solo a los WS de esa partida
        await manager.broadcast(
            {
                "titulo": "jugador_entro_lobby",
                "datos": {
                    "game_id": game_id,
                    "state": state_value,
                    "player_count": player_count,
                    "player_id": db_player.player_id,
                    "player_name": db_player.name,
                    "player_avatar": db_player.avatar,
                    "player_birthday": player_birthday,
                    "social_disgrace": db_player.social_disgrace,
                },
            },
            str(game_id),
        )

        # Broadcast global (lista de partidas)
        await manager.broadcast(
            {
                "titulo": "jugador_entro_lista",
                "datos": {"game_id": game_id, "player_count": player_count},
            }
        )

        return {
            "game_id": game_id,
            "player_id": db_player.player_id,
            "player_name": db_player.name,
            "birthday": db_player.birthday,
            "avatar": db_player.avatar,
            "social_disgrace": db_player.social_disgrace,
        }

    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al unirse a la partida: {str(e)}",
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
                detail=f"Se requieren al menos {db_game.min_players} jugadores para iniciar la partida",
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
            db.add(
                Turn(
                    game_id=game_id,
                    player_id=player_id,
                    turn_number=idx + 1,  
                )
            )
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
        regular_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id.is_(None),
                Card.discarded.is_(False),
            )
            .all()
        )

        # Construir mazo en tabla Deck con orden aleatorio único
        # Limpia cualquier mazo previo del mismo game
        db.query(Deck).filter(Deck.game_id == game_id).delete(synchronize_session=False)

        total = len(regular_cards)
        if total > 0:
            # Separar la única 'murderer_escapes' para ubicarla al final
            escape_card = next(
                (c for c in regular_cards if c.card_type == "murderer_escapes"), None
            )
            others = [c for c in regular_cards if c is not escape_card]

            # Posiciones para las demás
            posiciones_otros = list(range(1, len(others) + 1))
            random.shuffle(posiciones_otros)

            deck_rows = [
                Deck(
                    game_id=game_id,
                    card_id=card.card_id,
                    position_regular=pos,
                    discarded=False,
                )
                for card, pos in zip(others, posiciones_otros)
            ]

            # Poner 'murderer_escapes' última
            if escape_card:
                deck_rows.append(
                    Deck(
                        game_id=game_id,
                        card_id=escape_card.card_id,
                        position_regular=total,
                        discarded=False,
                    )
                )

            db.add_all(deck_rows)
            db.commit()

            # Crear draft: tomar primeras 3 por position_regular y marcarlas en draft
            draft_rows = (
                db.query(Deck, Card)
                .join(Card, Card.card_id == Deck.card_id)
                .filter(
                    Deck.game_id == game_id,
                    Deck.discarded.is_(False),
                    Deck.taken.is_(False),
                    Deck.position_regular.isnot(None),
                )
                .order_by(Deck.position_regular.asc())
                .limit(3)
                .all()
            )
            for idx, (d, _) in enumerate(draft_rows, start=1):
                d.draft = True
                d.position_draft = idx
                d.position_regular = None
                d.discarded = False
                d.taken = False
            if draft_rows:
                db.commit()

        # mandar por ws a la lista de partidas que la partida ha comenzado
        await manager.broadcast(
            {
                "titulo": "partida_empieza",
                "datos": {"game_id": game_id, "state": db_game.state},
            }
        )

        try:
            asyncio.create_task(_start_turn_timer(game_id, db))
        except Exception:
            pass

        # mandar todo al front
        return {"game_id": game_id, "state": db_game.state}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al iniciar la partida: {str(e)}",
        )

async def abandon_game_logic(player_id: int, ws_id: str, db) -> Dict:
    """
    Abandona una partida que no está iniciada:
      - Si el jugador NO es host: elimina al jugador del lobby.
      - Si el jugador es host: elimina la partida completa.
    """
    try:
        player = db.query(Player).filter(Player.player_id == player_id).first()
        if not player:
            raise HTTPException(status_code=404, detail="Jugador no encontrado")

        game = db.query(Game).filter(Game.game_id == player.game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        if game.state != "waiting":
            raise HTTPException(
                status_code=400,
                detail="Solo se puede abandonar la partida antes de que inicie",
            )

        game_id = game.game_id
        is_host = game.host_id == player_id

        if is_host:
            # Host abandona: borrar todo el lobby
            game.host_id = None
            db.commit()

            # Borrar jugadores del lobby
            db.query(Player).filter(Player.game_id == game_id).delete(
                synchronize_session=False
            )
            db.commit()

            # Borrar la partida
            db.delete(game)
            db.commit()

            # WS al room: avisar que el host salió y la partida se canceló
            await manager.broadcast(
                {
                    "titulo": "partida_cancelada",
                    "datos": {
                        "game_id": game_id,
                        "message": "El host ha abandonado la partida, la partida ha sido cancelada.",
                    },
                },
                str(game_id),
            )

            # Desasignar el game_id de todas las conexiones de ese room
            for g, w, _ in list(manager.connections):
                if g == str(game_id):
                    manager.set_game(w, None)

            # WS global: remover de la lista de partidas
            await manager.broadcast(
                {"titulo": "partida_eliminada", "datos": {"game_id": game_id}}
            )

            return {
                "game_id": game_id,
                "player_id": player_id,
                "game_deleted": True,
                "message": "El host ha abandonado la partida, la partida ha sido cancelada y borrada.",
            }

        # Jugador normal abandona
        db.delete(player)
        db.commit()

        remaining = db.query(Player).filter(Player.game_id == game_id).count()

        # WS al room: avisar que un jugador salió y actualizar conteo
        await manager.broadcast(
            {
                "titulo": "jugador_abandona_lobby",
                "datos": {
                    "game_id": game_id,
                    "exit_player_id": player_id,
                    "exit_player_name": player.name,
                    "player_count": remaining,
                    "message": "Un jugador ha abandonado el lobby.",
                },
            },
            str(game_id),
        )

        # Desasignar el game_id del WS de ese jugador
        manager.set_game(ws_id, None)

        # WS global opcional: actualizar contador en la lista
        await manager.broadcast(
            {
                "titulo": "jugador_salio_lista",
                "datos": {"game_id": game_id, "player_count": remaining},
            }
        )

        return {
            "game_id": game_id,
            "player_id": player_id,
            "game_deleted": False,
            "player_count": remaining,
            "message": "Un jugador ha abandonado el lobby.",
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al abandonar partida: {str(e)}"
        )

def get_player_hand_logic(player_id: int, game_id: int, db) -> Dict:
    """Obtener las cartas en la mano de un jugador"""
    try:
        # Obtener todas las cartas del jugador que no están descartadas
        player_cards = (
            db.query(Card)
            .filter(
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded == False,
            )
            .all()
        )

        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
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
                    "discarded": card.discarded,
                }
                for card in player_cards
            ],
            "discarded_cards": [
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "player_id": card.player_id,
                    "card_type": card.card_type,
                    "description": card.description,
                    "discarded": card.discarded,
                }
                for card in discarded_cards
            ],
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al obtener la mano del jugador: {str(e)}",
        )

async def discard_cards_logic(discard_data: Dict, db) -> Dict:
    """Descartar cartas de la mano de un jugador y registrar el descarte en Deck"""
    try:
        player_id = discard_data["player_id"]
        game_id = discard_data["game_id"]
        card_ids = discard_data["card_ids"]

        # Verificar que el jugador existe
        player = (
            db.query(Player)
            .filter(Player.player_id == player_id, Player.game_id == game_id)
            .first()
        )
        if not player:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Jugador no encontrado"
            )

        # Verificar que las cartas pertenecen al jugador y no están descartadas
        valid_cards = (
            db.query(Card)
            .filter(
                Card.card_id.in_(card_ids),
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded == False,
            )
            .all()
        )
        if len(valid_cards) != len(card_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Algunas cartas no son válidas para descartar",
            )

        # Si se descarta "Early Train To Paddington" (event '24'), se ejecuta su efecto
        early_event_cards = [
            c for c in valid_cards if c.card_type == "event" and c.description == "24"
        ]
        for ev_card in early_event_cards:
            # Ejecuta el evento: mueve 6 del mazo regular al descarte y elimina la carta del juego
            await play_event_logic(
                player_id, game_id, ev_card.card_id, db
            )

        # Excluir la(s) carta(s) 24 del flujo genérico (no van al descarte, fueron eliminadas)
        valid_cards = [
            c
            for c in valid_cards
            if not (c.card_type == "event" and c.description == "24")
        ]

        # Si solo se descartó Early Train, devolvemos estado actualizado sin procesar nada más
        if not valid_cards:
            updated_hand = get_player_hand_logic(player_id, game_id, db)
            discarded_cards = (
                db.query(Card)
                .join(Deck, Card.card_id == Deck.card_id)
                .filter(
                    Deck.game_id == game_id,
                    Deck.discarded == True,
                    Deck.position_discard.isnot(None),
                )
                .order_by(Deck.position_discard.asc())
                .all()
            )
            discarded_cards_serializable = [
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "card_type": card.card_type,
                    "description": card.description,
                }
                for card in discarded_cards
            ]
            await manager.broadcast(
                {
                    "titulo": "jugador_descarta",
                    "datos": {
                        "player_id": player_id,
                        "game_id": game_id,
                        "discarded_cards": discarded_cards_serializable,
                        "remaining_hand": updated_hand["hand"],
                    },
                },
                str(game_id),
            )
            return {
                "player_id": player_id,
                "game_id": game_id,
                "remaining_hand": updated_hand["hand"],
                "discarded_cards": discarded_cards_serializable,
            }

        # Marcar las cartas como descartadas
        for card in valid_cards:
            card.discarded = True
            card.player_id = None  # Quitar de la mano del jugador

        # Guardar los descartes en Deck (antes del commit)
        # Buscar la siguiente posición libre en Deck para descartes
        max_pos = (
            db.query(Deck.position_discard)
            .filter(Deck.game_id == game_id)
            .order_by(Deck.position_discard.desc())
            .first()
        )
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        for card in valid_cards:
            # Reutilizar la fila existente en Deck para esta carta
            deck_row = (
                db.query(Deck)
                .filter(Deck.game_id == game_id, Deck.card_id == card.card_id)
                .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
                .first()
            )
            if deck_row:
                deck_row.position_regular = None
                deck_row.position_draft = None
                deck_row.draft = False
                deck_row.taken = False
                deck_row.discarded = True
                deck_row.position_discard = next_pos
            else:
                # si por alguna razón no hay fila en Deck, crearla
                db.add(
                    Deck(
                        game_id=game_id,
                        card_id=card.card_id,
                        position_regular=None,
                        position_discard=next_pos,
                        discarded=True,
                        taken=False,
                        draft=False,
                    )
                )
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
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards
        ]

        # Obtener todas las cartas descartadas del jugador desde la base de datos
        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards
        ]

        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": updated_hand["hand"],
                },
            },
            str(game_id),
        )

        return {
            "player_id": player_id,
            "game_id": game_id,
            "remaining_hand": updated_hand["hand"],
            "discarded_cards": discarded_cards_serializable,
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al descartar cartas: {str(e)}",
        )

def _get_turn_lock(game_id: int) -> asyncio.Lock:
    lock = TURN_LOCKS.get(game_id)
    if not lock:
        lock = asyncio.Lock()
        TURN_LOCKS[game_id] = lock
    return lock

async def next_turn_logic(game_id: int, db, auto: bool = False) -> Dict:
    """Pasa el turno al siguiente jugador.
    auto=True indica que el pase proviene del cronómetro:
      - Si mano == 6: descarta 1 carta aleatoria antes de robar.
      - Si mano <= 5: solo roba hasta tener 6.
    Siempre termina el turno con exactamente 6 cartas (si el mazo lo permite).
    """
    # Obtener el juego
    async with _get_turn_lock(game_id):
        prev = TURN_TIMERS.get(game_id, {}).get("task")
        if prev and not prev.done():
            try:
                prev.cancel()
            except Exception:
                pass
        TURN_EPOCH[game_id] = TURN_EPOCH.get(game_id, 0) + 1

        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        
        current_player_id = game.turn_player_id

        if auto and game.state == "in_progress" and current_player_id:
            # Mano actual
            hand_cards = db.query(Card).filter(
                Card.game_id == game_id,
                Card.player_id == current_player_id,
                Card.discarded.is_(False)
            ).all()
            hand_count = len(hand_cards)

            # Caso: no hizo nada (6 cartas) => descartar una al azar
            if hand_count == 6 and hand_cards:
                import random
                to_discard = random.choice(hand_cards)

                # Preparar posición de descarte
                max_pos = db.query(Deck.position_discard).filter(
                    Deck.game_id == game_id
                ).order_by(Deck.position_discard.desc()).first()
                next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

                # Marcar carta
                to_discard.discarded = True
                to_discard.player_id = None

                deck_row = db.query(Deck).filter(
                    Deck.game_id == game_id, Deck.card_id == to_discard.card_id
                ).order_by(
                    Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc()
                ).first()
                if deck_row:
                    deck_row.position_regular = None
                    deck_row.position_draft = None
                    deck_row.draft = False
                    deck_row.taken = False
                    deck_row.discarded = True
                    deck_row.position_discard = next_pos
                else:
                    db.add(Deck(
                        game_id=game_id,
                        card_id=to_discard.card_id,
                        position_regular=None,
                        position_discard=next_pos,
                        discarded=True,
                        taken=False,
                        draft=False
                    ))
                db.flush()

                # Payload descarte
                discarded_cards_all = db.query(Card).join(
                    Deck, Card.card_id == Deck.card_id
                ).filter(
                    Deck.game_id == game_id,
                    Deck.discarded.is_(True),
                    Deck.position_discard.isnot(None)
                ).order_by(Deck.position_discard.asc()).all()

                discarded_payload = [{
                    "card_id": c.card_id,
                    "game_id": c.game_id,
                    "card_type": c.card_type,
                    "description": c.description
                } for c in discarded_cards_all]

                remaining_hand = db.query(Card).filter(
                    Card.game_id == game_id,
                    Card.player_id == current_player_id,
                    Card.discarded.is_(False)
                ).all()
                remaining_hand_payload = [{
                    "card_id": c.card_id,
                    "card_type": c.card_type,
                    "description": c.description
                } for c in remaining_hand]

                await manager.broadcast({
                    "titulo": "jugador_descarta",
                    "datos": {
                        "player_id": current_player_id,
                        "game_id": game_id,
                        "discarded_cards": discarded_payload,
                        "remaining_hand": remaining_hand_payload
                    }
                }, str(game_id))

                hand_count = len(remaining_hand)

            # Robar hasta tener 6 si falta
            if hand_count < 6:
                try:
                    await robar_logic(str(game_id), str(current_player_id), db)
                except HTTPException:
                    pass  # Si no puede robar, continuar igualmente

        # Obtener el orden de turnos
        turn_order = get_turn_order(game_id, db)
        if not turn_order or len(turn_order) == 0:
            raise HTTPException(
                status_code=400, detail="No hay orden de turnos definido para esta partida"
            )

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

        await manager.broadcast(
            {
                "titulo": "cambio_de_turno",
                "datos": {"game_id": game_id, "new_turn_player_id": next_player_id},
            },
            str(game_id),
        )

        try:
            asyncio.create_task(_start_turn_timer(game_id, db))
        except Exception:
            pass

        # Devolver el nuevo jugador con el turno
        return {"game_id": game_id, "new_turn_player_id": next_player_id, "auto": auto}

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
            raise HTTPException(
                status_code=400,
                detail="No puedes robar cartas si ya tienes 6 o más cartas en la mano",
            )

        # Query base

        query = (
            db.query(Deck, Card)
            .join(Card, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id_int,
                Deck.discarded.is_(False),
                Deck.taken.is_(False),
                Deck.draft.is_(False),
                Deck.position_regular.isnot(None),
                Card.game_id == game_id_int,
                Card.player_id.is_(None),
                Card.discarded.is_(False),
                Card.card_type != "murderer_escapes",
            )
            .order_by(Deck.position_regular.asc())
            .limit(amount)
        )

        try:
            if db.bind and db.bind.dialect.name != "sqlite":
                query = query.with_for_update()
        except Exception:
            pass

        # Cartas restantes en mazo (Deck no descartado)
        remaining = game_service.remaining_cards(game_id_int)

        rows = query.all()

        # Si quedan 1 o menos, finalizar partida y anunciar ganadores
        if remaining - len(rows) <= 1:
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
                        "winner_murderer": murderer_player.player_id
                        if murderer_player
                        else None,
                        "winner_accomplice": accomplice_player.player_id
                        if accomplice_player
                        else None,
                    },
                }
                await manager.broadcast(jsonable_encoder(end_payload), str(game_id_int))

                return {
                    "game_id": game_id_int,
                    "state": game.state,
                    "winner_murderer": murderer_player and murderer_player.player_id,
                    "winner_accomplice": accomplice_player
                    and accomplice_player.player_id,
                }

        # Asignar al jugador y sacar del mazo
        for deck_row, card in rows:
            card.player_id = player_id_int
            deck_row.taken = True
            deck_row.position_regular = None
        db.flush()

        # Mano completa del jugador (no descartadas)
        hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id_int,
                Card.player_id == player_id_int,
                Card.discarded.is_(False),
            )
            .all()
        )

        new_player_hand_payload = [
            {
                "card_id": c.card_id,
                "game_id": c.game_id,
                "player_id": c.player_id,
                "card_type": c.card_type,
                "description": c.description,
                "discarded": c.discarded,
            }
            for c in hand_cards
        ]

        ws_payload = {
            "titulo": "jugador_repone",
            "datos": {
                "game_id": game_id_int,
                "player_id": player_id_int,
                "new_player_hand": new_player_hand_payload,
                "remaining": remaining - len(rows),
            },
        }
        await manager.broadcast(jsonable_encoder(ws_payload), str(game_id_int))

        db.commit()
        return {
            "game_id": game_id_int,
            "player_id": player_id_int,
            "new_player_hand": new_player_hand_payload,
            "remaining": remaining - len(rows),
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al robar cartas: {str(e)}")

async def choose_player_logic(choose_data: Dict, db) -> Dict:
    """Completar acción de set eligiendo jugador objetivo"""
    try:
        set_id = choose_data["set_id"]
        player_id = choose_data["player_id"]
        game_id = choose_data["game_id"]
        target_player_id = choose_data["target_player_id"]

        # Obtener el set
        detective_set = (
            db.query(Sets)
            .filter(
                Sets.set_id == set_id,
                Sets.game_id == game_id,
                Sets.player_id == player_id,
                Sets.status == "complete",
            )
            .first()
        )

        if not detective_set:
            raise HTTPException(status_code=404, detail="Set no encontrado")

        secrets = db.query(Secret).filter(Secret.game_id == game_id).all()
        secrets_payload = [
            {
                "secret_id": s.secret_id,
                "description": s.description,
                "player_id": s.player_id,
                "revealed": s.revealed,
            }
            for s in secrets
        ]
        # marcar set como usado (las cartas quedan asociadas al set en mesa)
        db.commit()

        detective_code = detective_set.detective_type
        detective_names = {
            "7": "Hercule Poirot",
            "8": "Miss Marple",
            "9": "Mr Satterthwaite",
            "10": "Parker Pyne",
            "11": "Lady Eileen Brent",
            "12": "Tommy Beresford",
            "13": "Tuppence Beresford",
            "12_13": "Tommy & Tuppence Beresford",
        }
        detective_name = detective_names.get(detective_code, detective_code)

        # No marcamos played aún; devolvemos instrucción para el cliente
        ws_payload = {
            "titulo": "elegir_secreto_set",
            "datos": {
                "game_id": game_id,
                "action_name": "elegir_secreto_set",
                "actor_player_id": player_id,
                "target_player_id": target_player_id,
                "set_name": detective_name,
                "set_id": detective_set.set_id,
                "secrets": secrets_payload,
            },
        }
        await manager.broadcast(jsonable_encoder(ws_payload), str(game_id))

        return {
            "message": "Jugador objetivo seleccionado: debe elegir qué secreto revelar",
            "event_executed": "detective_choose_player",
            "game_id": game_id,
            "player_id": player_id,
            "additional_data": {
                "set_id": set_id,
                "owner_player_id": player_id,
                "target_player_id": target_player_id,
                "action_type": "elegir_secreto_set",
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al elegir jugador: {str(e)}"
        )

async def choose_secret_logic(choose_data: Dict, db) -> Dict:
    try:
        set_id = choose_data["set_id"]
        player_id = choose_data["player_id"]
        game_id = choose_data["game_id"]
        secret_id = choose_data["secret_id"]

        # Obtener el set
        detective_set = (
            db.query(Sets)
            .filter(
                Sets.set_id == set_id,
                Sets.game_id == game_id,
                Sets.status == "complete", 
            )
            .first()
        )

        if not detective_set:
            raise HTTPException(status_code=404, detail="Set no encontrado")

        # DETECTAR CASOS ESPECIALES ANTES de llamar a los handlers

        set_cards = db.query(SetCards).filter(SetCards.set_id == set_id).all()
        card_ids = [sc.card_id for sc in set_cards]
        cards_in_set = db.query(Card).filter(Card.card_id.in_(card_ids)).all()

        has_harley_quin = any(c.description == "14" for c in cards_in_set)

        if detective_set.detective_type in [
            "11",
            "12",
            "13",
            "12_13",
        ]:  # CASOS DE ELEGIR_JUGADOR + ELEGIR_SECRETO
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.player_id == player_id,  # El secreto es del que elige
                )
                .first()
            )

            if not secret:
                raise HTTPException(
                    status_code=404, detail="Secreto no válido para el jugador objetivo"
                )

            secret.revealed = True
            detective_set.status = "played"

            game = db.query(Game).filter(Game.game_id == game_id).first()
            game.event_active = None
            db.commit()

            if secret.description == "3":
                await revelar_asesino_logic(db, game_id, manager)

            await manager.broadcast(
                {
                    "titulo": "revelar_secreto",
                    "datos": {
                        "message": "El jugador objetivo reveló un secreto",
                        "game_id": game_id,
                        "set_id": set_id,
                        "target_player_id": secret.player_id,
                        "secret_id": secret.secret_id,
                        "secreto_revelado": secret.revealed,
                    },
                },
                str(game_id),
            )

            await _broadcast_social_disgrace(db, game_id, [secret.player_id])

            return {
                "message": "Secreto revelado por el jugador objetivo",
                "event_executed": "target_choose_and_reveal_secret",
                "game_id": game_id,
                "player_id": player_id,
            }

        elif detective_set.detective_type == "9":  # SATTERTHWAITE
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.player_id == player_id,
                )
                .first()
            )
            if not secret:
                raise HTTPException(
                    status_code=404, detail="Secreto no válido para el jugador objetivo"
                )

            # Revelar primero
            secret.revealed = True
            detective_set.status = "played"

            if secret.description == "3":
                await revelar_asesino_logic(db, game_id, manager)

            await manager.broadcast(
                {
                    "titulo": "revelar_secreto",
                    "datos": {
                        "message": "El jugador objetivo reveló un secreto",
                        "game_id": game_id,
                        "set_id": set_id,
                        "target_player_id": secret.player_id,
                        "secret_id": secret.secret_id,
                        "secreto_revelado": secret.revealed,
                    },
                },
                str(game_id),
            )

            # tras revelar, actualizar desgracia social del jugador objetivo
            await _broadcast_social_disgrace(db, game_id, [secret.player_id])

            # Si el set tiene Harley Quin (14): transferir boca abajo al dueño
            if has_harley_quin:
                message = "Secreto transferido al dueño del set (boca abajo)"

                if secret.description in ["3", "4"]:
                    message = ("Secreto de tipo Complice no puede ser transferido",)
                    await manager.broadcast(
                        {
                            "titulo": "robar_complice",
                            "datos": {
                                "game_id": game_id,
                                "set_id": set_id,
                                "from_player_id": player_id,
                                "secret_id": secret.secret_id,
                                "error": message,
                            },
                        },
                        str(game_id),
                    )

                else:
                    owner_id = detective_set.player_id
                    secret.player_id = owner_id
                    secret.revealed = False
                    message = "Secreto transferido al dueño del set (boca abajo)"
                    db.commit()

                    await manager.broadcast(
                        {
                            "titulo": "robar_secreto",
                            "datos": {
                                "game_id": game_id,
                                "set_id": set_id,
                                "from_player_id": player_id,
                                "to_player_id": owner_id,
                                "secret_id": secret.secret_id,
                                "secreto_revelado": secret.revealed,
                                "error": message,
                            },
                        },
                        str(game_id),
                    )

                    # actualizar desgracia social de ambos (quien pierde y quien recibe)
                    await _broadcast_social_disgrace(db, game_id, [player_id, owner_id])
                
                game = db.query(Game).filter(Game.game_id == game_id).first()
                game.event_active = None
                db.commit()

                return {
                    "message": message,
                    "event_executed": "satterthwaite_harley_transfer",
                    "game_id": game_id,
                    "player_id": player_id,
                }
            game = db.query(Game).filter(Game.game_id == game_id).first()
            game.event_active = None
            db.commit()

            # Sin Harley: solo revelar
            return {
                "message": "Secreto revelado por el jugador objetivo",
                "event_executed": "target_choose_and_reveal_secret",
                "game_id": game_id,
                "player_id": player_id,
            }

        elif detective_set.detective_type == "10":  # PARKER PYNE
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.revealed == True,
                )
                .first()
            )
            if not secret:
                raise HTTPException(
                    status_code=404, detail="Secreto no válido o no revelado"
                )
            secret.revealed = False
            detective_set.status = "played"

            game = db.query(Game).filter(Game.game_id == game_id).first()
            game.event_active = None
            db.commit()

            await manager.broadcast(
                {
                    "titulo": "ocultar_secreto",
                    "datos": {
                        "message": "El jugador objetivo ocultó un secreto",
                        "game_id": game_id,
                        "set_id": set_id,
                        "target_player_id": secret.player_id,
                        "secret_id": secret.secret_id,
                        "secreto_revelado": secret.revealed,
                    },
                },
                str(game_id),
            )

            # actualizar desgracia social del jugador objetivo al ocultar
            await _broadcast_social_disgrace(db, game_id, [secret.player_id])

            return {
                "message": "Secreto ocultado por el jugador objetivo",
                "event_executed": "target_choose_and_reveal_secret",
                "game_id": game_id,
                "player_id": player_id,
            }
        elif detective_set.detective_type in ["7", "8"]:  # POIROT o MISS MARPLE
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.revealed == False,
                )
                .first()
            )

            if not secret:
                raise HTTPException(status_code=404, detail="Secreto no válido")

            secret.revealed = True
            detective_set.status = "played"

            game = db.query(Game).filter(Game.game_id == game_id).first()
            game.event_active = None
            db.commit()

            if secret.description == "3":
                await revelar_asesino_logic(db, game_id, manager)

            await manager.broadcast(
                {
                    "titulo": "revelar_secreto",
                    "datos": {
                        "message": "El jugador objetivo reveló un secreto",
                        "game_id": game_id,
                        "set_id": set_id,
                        "target_player_id": secret.player_id,
                        "secret_id": secret.secret_id,
                        "secreto_revelado": secret.revealed,
                    },
                },
                str(game_id),
            )

            # actualizar desgracia social del jugador objetivo
            await _broadcast_social_disgrace(db, game_id, [secret.player_id])

            return {
                "message": "Secreto revelado por el jugador objetivo",
                "event_executed": "target_choose_and_reveal_secret",
                "game_id": game_id,
                "player_id": player_id,
            }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al elegir secreto: {str(e)}"
        )

# gestor de jugar carta
async def play_card_logic(play_data: Dict, db) -> Dict:
    """
    Gestor de eventos para jugar cartas.
    Determina qué acción tomar según la descripción de la carta.
    """
    try:
        player_id = play_data["player_id"]
        game_id = play_data["game_id"]
        card_ids = play_data["card_ids"]

        if len(card_ids) == 1:
            # Si es Ariadne Oliver (desc "15"), necesita elegir set objetivo
            card = (
                db.query(Card)
                .filter(
                    Card.card_id == card_ids[0],
                    Card.player_id == player_id,
                    Card.game_id == game_id,
                    Card.discarded.is_(False),
                )
                .first()
            )

            if not card:
                raise HTTPException(status_code=404, detail="Carta no encontrada")
            
            if card.card_type == "detective":
                description = str(card.description)
                
                if description == "14":
                    raise HTTPException(status_code=400, detail="Harley Quin no puede agregarse a sets existentes")
                
                game = db.query(Game).filter(Game.game_id == game_id).first()
                if not game:
                    raise HTTPException(status_code=404, detail="Partida no encontrada")
                if game.turn_player_id != player_id:
                    raise HTTPException(status_code=400, detail="No es tu turno")
                
                
                if description == "15":
                    # Ariadne: solo sets de OTROS jugadores
                    set_list = db.query(Sets).filter(Sets.status == "played").all()
                else:
                    # Otras cartas detective: solo sets PROPIOS que sean compatibles
                    player_sets = db.query(Sets).filter(Sets.player_id == player_id, Sets.status == "played").all()
                    candidate_sets = []
                    for s in player_sets:
                        set_code = str(s.detective_type)
                        # Verificar compatibilidad (incluyendo hermanos Beresford)
                        valid = (
                            (description == set_code) or
                            ({description, set_code} == {"12", "13"}) or  # Tommy + Tuppence
                            (set_code == "12_13" and description in {"12", "13"}) or  # Set conjunto
                            (description == "14")  # Harley Quin es comodín
                        )
                        if valid:
                            candidate_sets.append(s)
                    
                    set_list = candidate_sets
                
                event_type = "add_card_to_set"

                # Construir el payload para ambos casos
                sets_payload = []
                for s in set_list:
                    set_cards = db.query(SetCards).filter(SetCards.set_id == s.set_id).all()
                    sc_ids = [sc.card_id for sc in set_cards]
                    cards = db.query(Card).filter(Card.card_id.in_(sc_ids)).all()
                    owner = db.query(Player).filter(Player.player_id == s.player_id).first()
                    sets_payload.append({
                        "set_id": s.set_id,
                        "detective_type": s.detective_type,
                        "owner_player_id": s.player_id,
                        "owner_player_name": owner.name if owner else None,
                        "cards": [{"card_id": c.card_id, "description": c.description} for c in cards]
                    })

                game.event_active = "choose_set_to_extend"
                db.commit()

                await manager.broadcast({
                    "titulo": "elegir_set",
                    "datos": {
                        "game_id": game_id,
                        "actor_player_id": player_id,
                        "card_id": card.card_id,
                        "card_description": description,
                        "event_type": event_type,
                        "sets": sets_payload
                    }
                }, str(game_id))

                return {
                    "message": "Elige un set para agregar la carta",
                    "event_executed": "choose_set_to_extend",
                    "game_id": game_id,
                    "player_id": player_id,
                    "additional_data": {
                        "card_id": card.card_id,
                        "candidates": [s.set_id for s in set_list]
                    }
                }
            
            
            # En cualquier otro caso de 1 carta => evento normal
            return await play_event_logic(player_id, game_id, card_ids[0], db)

        if len(card_ids) > 1:
            # SET DE DETECTIVES (con soporte comodín '14')
            game = db.query(Game).filter(Game.game_id == game_id).first()
            if not game:
                raise HTTPException(status_code=404, detail="Partida no encontrada")
            if game.turn_player_id != player_id:
                raise HTTPException(status_code=400, detail="No es tu turno")
            return await _create_detective_set_logic(player_id, game_id, card_ids, db)

        raise HTTPException(status_code=400, detail="Debe proporcionar card_ids")

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al jugar la carta: {str(e)}",
        )

async def play_devious_blackmailed(from_player_id: int, to_player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Devious: Blackmailed (desc '26').
    El objetivo (to_player_id) elige uno de sus secretos y se lo muestra SOLO al jugador from_player_id.
    No se revela el secreto (no cambia la DB del secreto).
    Flujo:
      1) Validar game, jugadores y carta devious en mano del actor (from_player_id).
      2) Descartar la devious (registrar en Deck) y notificar 'jugador_descarta'.
      3) Preparar lista de secretos NO revelados del objetivo.
      4) Guardar estado en memoria BLACKMAILED_STATE[game_id] = {from, to, event_card_id}.
      5) event_active = "blackmailed_choose_secret".
      6) Broadcast 'elegir_secreto_evento' dirigido al objetivo (actor_player_id = to_player_id).
      7) Retorna payload de control.
    """
    try:
        # Validar partida y jugadores
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        actor = (
            db.query(Player)
            .filter(Player.player_id == from_player_id, Player.game_id == game_id)
            .first()
        )
        target = (
            db.query(Player)
            .filter(Player.player_id == to_player_id, Player.game_id == game_id)
            .first()
        )
        if not actor or not target:
            raise HTTPException(status_code=404, detail="Jugador(es) no encontrado(s)")

        # Validar carta devious '26' en mano del actor
        devious_card = (
            db.query(Card)
            .filter(
                Card.card_id == card_id,
                Card.game_id == game_id,
                Card.player_id == to_player_id,
                Card.discarded.is_(False),
                Card.card_type == "devious",
            )
            .first()
        )
        if not devious_card:
            raise HTTPException(status_code=404, detail="Carta devious no encontrada en mano del actor")

        # Secretos NO revelados del objetivo (tiene sentido que sean no revelados)
        secrets_q = (
            db.query(Secret)
            .filter(
                Secret.game_id == game_id,
                Secret.player_id == to_player_id,
                Secret.revealed.is_(False),
            )
            .all()
        )
        if not secrets_q:
            raise HTTPException(status_code=400, detail="El jugador objetivo no tiene secretos no revelados")

        # Descartar la devious y registrar en Deck
        max_pos = (
            db.query(Deck.position_discard)
            .filter(Deck.game_id == game_id)
            .order_by(Deck.position_discard.desc())
            .first()
        )
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        deck_row = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == card_id)
            .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
            .first()
        )
        # Marcar carta como descartada
        devious_card.discarded = True
        devious_card.player_id = None
        if deck_row:
            deck_row.discarded = True
            deck_row.position_regular = None
            deck_row.position_draft = None
            deck_row.draft = False
            deck_row.taken = False
            deck_row.position_discard = next_pos
        else:
            db.add(
                Deck(
                    game_id=game_id,
                    card_id=card_id,
                    discarded=True,
                    position_discard=next_pos,
                )
            )
        db.flush()

        # Mano del actor después del descarte (para payload)
        actor_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == from_player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        actor_remaining_hand = [
            {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
            for c in actor_hand_cards
        ]
        # Descartes para payload
        discarded_cards_all = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(Deck.game_id == game_id, Deck.discarded.is_(True), Deck.position_discard.isnot(None))
            .order_by(Deck.position_discard.asc())
            .all()
        )
        discarded_cards_payload = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards_all
        ]
        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": from_player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_payload,
                    "remaining_hand": actor_remaining_hand,
                },
            },
            str(game_id),
        )

        # Guardar estado del evento (para saber a quién mostrar en privado)
        BLACKMAILED_STATE[game_id] = {
            "from_player_id": from_player_id,
            "to_player_id": to_player_id,
            "event_card_id": card_id,
        }

        # Preparar secretos del objetivo para que él elija
        secrets_payload = [
            {
                "secret_id": s.secret_id,
                "description": s.description,
                "player_id": s.player_id,
                "revealed": s.revealed,
            }
            for s in secrets_q
        ]

        # Marcar evento activo
        game.event_active = "blackmailed_choose_secret"
        db.commit()

        # Enviar al objetivo el cuadro de selección (actor_player_id = to_player_id)
        await manager.broadcast(
            {
                "titulo": "elegir_secreto_evento",
                "datos": {
                    "game_id": game_id,
                    "event_name": game.event_active,
                    "actor_player_id": to_player_id,
                    "event_card_id": card_id,
                    "secrets": secrets_payload,
                },
            },
            str(game_id),
        )

        return {
            "event_name": "blackmailed",
            "message": "El jugador objetivo debe elegir un secreto para mostrar en privado",
            "additional_data": {
                "target_player_id": to_player_id,
                "event_card_id": card_id,
                "available_secret_ids": [s["secret_id"] for s in secrets_payload],
            },
            "game_id": game_id,
            "player_id": from_player_id,
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en Blackmailed: {str(e)}")


async def play_devious_social_faux_pas(to_player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Fuerza al jugador objetivo (to_player_id) a revelar uno de sus secretos (a elección).
    Flujo:
      1. Validar partida y carta devious en mano de su dueño.
      2. Descartar la carta devious (registrar en Deck).
      3. Preparar lista de secretos NO revelados del objetivo.
      4. Marcar game.event_active = "social_faux_pas_choose_secret".
      5. Broadcast 'elegir_secreto_evento' para que SOLO el objetivo elija.
      6. Retornar payload de control.
    Luego el objetivo llama /elegir_secreto_evento -> robar_secreto_event_logic para revelar.
    """
    try:
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        # Carta devious (description '27') en mano de su dueño (actor)
        devious_card = (
            db.query(Card)
            .filter(
                Card.card_id == card_id,
                Card.game_id == game_id,
                Card.discarded.is_(False),
                Card.card_type == "devious",
            )
            .first()
        )
        if not devious_card:
            raise HTTPException(status_code=404, detail="Carta devious no encontrada")

        actor_player_id = devious_card.player_id
        if actor_player_id is None:
            raise HTTPException(status_code=400, detail="Carta devious no está en mano de un jugador")

        # Secretos NO revelados del objetivo
        unrevealed_secrets = (
            db.query(Secret)
            .filter(
                Secret.game_id == game_id,
                Secret.player_id == to_player_id,
                Secret.revealed.is_(False),
            )
            .all()
        )
        if not unrevealed_secrets:
            raise HTTPException(
                status_code=400,
                detail="El jugador objetivo no tiene secretos para revelar",
            )

        # Descartar la carta devious
        max_pos = (
            db.query(Deck.position_discard)
            .filter(Deck.game_id == game_id)
            .order_by(Deck.position_discard.desc())
            .first()
        )
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        devious_deck_row = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == card_id)
            .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
            .first()
        )
        devious_card.discarded = True
        devious_card.player_id = None
        if devious_deck_row:
            devious_deck_row.discarded = True
            devious_deck_row.position_regular = None
            devious_deck_row.position_draft = None
            devious_deck_row.draft = False
            devious_deck_row.taken = False
            devious_deck_row.position_discard = next_pos
        else:
            db.add(
                Deck(
                    game_id=game_id,
                    card_id=card_id,
                    discarded=True,
                    position_discard=next_pos,
                )
            )
        db.flush()

        # Mano del actor después del descarte
        actor_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == actor_player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        actor_remaining_hand = [
            {
                "card_id": c.card_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in actor_hand_cards
        ]

        # Broadcast del descarte (reusa formato existente)
        discarded_cards_all = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )
        discarded_cards_payload = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards_all
        ]
        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": actor_player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_payload,
                    "remaining_hand": actor_remaining_hand,
                },
            },
            str(game_id),
        )

        # Preparar secretos del objetivo para elegir (solo los suyos)
        secrets_payload = [
            {
                "secret_id": s.secret_id,
                "description": s.description,
                "player_id": s.player_id,
                "revealed": s.revealed,
            }
            for s in unrevealed_secrets
        ]

        # Marcar evento activo específico
        game.event_active = "social_faux_pas_choose_secret"
        db.commit()

        # Broadcast para selección de secreto (actor_player_id = objetivo que debe elegir)
        await manager.broadcast(
            {
                "titulo": "elegir_secreto_evento",
                "datos": {
                    "game_id": game_id,
                    "event_name": game.event_active,
                    "actor_player_id": to_player_id,      # el que debe elegir
                    "event_card_id": card_id,
                    "secrets": secrets_payload,
                },
            },
            str(game_id),
        )

        return {
            "event_name": "social_faux_pas",
            "message": "Jugador objetivo debe elegir un secreto para revelar",
            "additional_data": {
                "target_player_id": to_player_id,
                "secrets": [s["secret_id"] for s in secrets_payload],
                "event_card_id": card_id,
            },
            "game_id": game_id,
            "player_id": actor_player_id,
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Error en social_faux_pas: {str(e)}",
        )

# gestor de detectives
async def _create_detective_set_logic(
    player_id: int, game_id: int, card_ids: List[int], db
) -> Dict:
    """Lógica para crear sets de detectives (múltiples cartas)"""
    try:
        # Verificar cartas válidas del jugador
        cards = (
            db.query(Card)
            .filter(
                Card.card_id.in_(card_ids),
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded.is_(False),
            )
            .all()
        )

        if len(cards) != len(card_ids):
            raise HTTPException(status_code=400, detail="Algunas cartas no son válidas")

        # Soporte comodín '14': permitir que el resto sean todas del mismo detective
        non_wild = [c for c in cards if c.description != "14"]
        if not non_wild:
            raise HTTPException(
                status_code=400,
                detail="El comodín requiere al menos una carta de detective original",
            )

        base_descs = {c.description for c in non_wild}

        # Aceptar set mixto Tommy+Tuppence ("12"+"13")
        if base_descs == {"12", "13"}:
            detective_code = "12_13"
        elif len(base_descs) == 1:
            detective_code = next(iter(base_descs))
        else:
            raise HTTPException(
                status_code=400,
                detail="Las cartas del set deben ser del mismo detective (se permite comodín)",
            )

        required = DETECTIVE_REQUIRED.get(detective_code)
        if not required:
            raise HTTPException(
                status_code=400, detail="Detective no válido para formar set"
            )

        if len(cards) != required:
            raise HTTPException(
                status_code=400,
                detail=f"Se necesitan {required} cartas para formar el set",
            )

        # Registra el set
        detective_names = {
            "7": "Hercule Poirot",
            "8": "Miss Marple",
            "9": "Mr Satterthwaite",
            "10": "Parker Pyne",
            "11": "Lady Eileen Brent",
            "12": "Tommy Beresford",
            "13": "Tuppence Beresford",
            "12_13": "Tommy & Tuppence Beresford",
        }
        detective_name = detective_names.get(detective_code, detective_code)

        # Action type según detective
        if detective_code in {"7", "8", "10"}:
            action_type = "elegir_secreto_set"
        elif detective_code in {"9", "11", "12", "13", "12_13"}:
            action_type = "elegir_jugador_set"

        detective_set = Sets(
            game_id=game_id,
            player_id=player_id,
            detective_type=detective_code,
            status="complete",
            cards_required=required,
        )
        db.add(detective_set)
        db.flush()

        for card in cards:
            db.add(SetCards(set_id=detective_set.set_id, card_id=card.card_id))
            card.player_id = None  # sale de la mano
            deck_row = (
                db.query(Deck)
                .filter(Deck.game_id == game_id, Deck.card_id == card.card_id)
                .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
                .first()
            )
            if deck_row:
                deck_row.taken = True
                deck_row.draft = False
                deck_row.position_regular = None
                deck_row.position_draft = None
                deck_row.discarded = False

        db.commit()

        set_cards_payload = [
            {
                "card_id": c.card_id,
                "description": c.description,
                "card_type": c.card_type,
            }
            for c in cards
        ]
        remaining_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        remaining_hand_payload = [
            {
                "card_id": c.card_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in remaining_hand_cards
        ]
        players = (
            db.query(Player)
            .filter(Player.game_id == game_id, Player.player_id != player_id)
            .all()
        )
        players_payload = [{"player_id": p.player_id, "name": p.name} for p in players]
        secrets = db.query(Secret).filter(Secret.game_id == game_id).all()
        secrets_payload = [
            {
                "secret_id": s.secret_id,
                "description": s.description,
                "player_id": s.player_id,
                "revealed": s.revealed,
            }
            for s in secrets
        ]

        game = db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = detective_name
        db.commit()

        if action_type == "elegir_jugador_set":
            ws_payload = {
                "titulo": action_type,
                "datos": {
                    "game_id": game_id,
                    "action_name": action_type,
                    "actor_player_id": player_id,
                    "set_id": detective_set.set_id,
                    "set_name": detective_name,
                    "players": players_payload,
                },
            }
        elif action_type == "elegir_secreto_set":
            ws_payload = {
                "titulo": action_type,
                "datos": {
                    "game_id": game_id,
                    "action_name": action_type,
                    "actor_player_id": player_id,
                    "set_id": detective_set.set_id,
                    "set_name": detective_name,
                    "secrets": secrets_payload,
                },
            }
        else:
            exception = Exception("Tipo de acción desconocido")
            raise exception

        await manager.broadcast(
            {
                "titulo": "set_creado",
                "datos": {
                    "game_id": game_id,
                    "player_id": player_id,
                    "set_id": detective_set.set_id,
                    "set_name": detective_name,
                    "set_cards": set_cards_payload,
                    "remaining_hand": remaining_hand_payload,
                },
            },
            str(game_id),
        )
        try:
            await manager.broadcast(jsonable_encoder(ws_payload), str(game_id))
        except Exception:
            # Ignorar errores de WS después del commit
            pass

        if action_type in ["elegir_jugador_set", "elegir_secreto_set"]:
            return {
                "message": f"Set de {detective_name} creado - Elige objetivo"
                if action_type != "choose_secret"
                else f"Set de {detective_name} creado - Elige secreto",
                "event_executed": "detective_set_created",
                "game_id": game_id,
                "player_id": player_id,
                "additional_data": {
                    "set_id": detective_set.set_id,
                    "detective_type": detective_name,
                    "action_type": action_type,
                    "set_cards": set_cards_payload,
                },
            }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al crear set de detective: {str(e)}"
        )

# gestor de eventos
async def play_event_logic(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Gestor de eventos para jugar cartas.
    Determina qué acción tomar según la descripción de la carta.
    """
    try:

        # Verificar que la carta existe y pertenece al jugador
        card = (
            db.query(Card)
            .filter(
                Card.card_id == card_id,
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded == False,
            )
            .first()
        )

        if not card:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carta no encontrada o no está en tu mano",
            )

        # Verificar que es el turno del jugador
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Partida no encontrada"
            )

        if game.turn_player_id != player_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="No es tu turno"
            )

        # Gestor de eventos - Determinar qué función ejecutar según la descripción
        event_handlers = {
            # Event cards
            "17": play_cards_off_the_table,
            "18": play_another_victim,
            "19": play_dead_card_folly,
            "20": play_look_into_ashes,
            "21": play_card_trade,
            "22": play_and_then_there_was_one_more,
            "23": play_delay_murderer_escape,
            "24": play_early_train_to_paddington,
            "25": play_point_your_suspicions,
        }

        handler = event_handlers.get(card.description)

        if not handler:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evento no encontrado para la carta con descripción: {card.description}",
            )
    
            # Ventana simple para eventos instantáneos (sin timers del backend)
        event_code = str(card.description)
        instant_codes = {"23", "24"}

        if event_code in instant_codes:
            # Si hay al menos un jugador con NSF, marcamos pendiente y devolvemos deadline para que el front maneje la cuenta regresiva
            try:
                nsf_rows = (
                    db.query(Card.player_id)
                    .filter(
                        Card.game_id == game_id,
                        Card.player_id != player_id,
                        Card.card_type == "not_so_fast",
                        Card.discarded.is_(False),
                    )
                    .distinct()
                    .all()
                )
                nsf_holders = [r[0] for r in nsf_rows]
            except Exception:
                nsf_holders = []

            if nsf_holders:
                game.event_active = f"pending_event:{event_code}"
                db.commit()
                
                await manager.broadcast(
                    {
                        "titulo": "evento_pendiente",
                        "datos": {
                            "game_id": game_id,
                            "actor_player_id": player_id,
                            "event_code": event_code,
                            "event_card_id": card_id,
                        },
                    },
                    str(game_id),
                )
                
                return {
                    "message": "Esperando Not So Fast (ventana de gracia)",
                    "event_executed": "confirm_event_pending",
                    "game_id": game_id,
                    "player_id": player_id,
                    "additional_data": {
                        "effect_type": "event",
                        "event_code": event_code,
                        "event_card_id": card_id,
                    },
                }

        
        result = await handler(player_id, game_id, card_id, db)
        return {
            "message": result.get("message", "Evento ejecutado"),
            "event_executed": result.get("event_name", handler.__name__),
            "game_id": game_id,
            "player_id": player_id,
            "additional_data": result.get("additional_data", {}),
        }


    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al jugar la carta: {str(e)}",
        )

async def confirmar_evento_logic(body: Dict, db) -> Dict:
    """
    Confirma que no se jugará Not So Fast y aplica el efecto original.
    Espera:
      - effect_type == "event"
      - game_id, player_id (actor), event_code (str de la desc), event_card_id
    """
    try:
        game_id = int(body["game_id"])
        player_id = int(body["player_id"])
        event_card_id = int(body["event_card_id"])

        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        # Validar que la carta sigue en mano y obtener el código del evento desde la carta
        card = (
            db.query(Card)
            .filter(
                Card.card_id == event_card_id,
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded.is_(False),
                Card.card_type == "event",
            )
            .first()
        )
        if not card:
            raise HTTPException(status_code=404, detail="Carta de evento no válida")
        event_code = str(card.description)

        # Si hay un pending_event, validar que coincida (sin deadlines en backend)
        active = game.event_active or ""
        if active.startswith("pending_event:"):
            try:
                parts = active.split(":")
                if len(parts) != 2:
                    raise ValueError("formato inválido")
                active_code = parts[1]
            except Exception:
                raise HTTPException(status_code=409, detail="Estado de evento pendiente inválido")
            if active_code != event_code:
                raise HTTPException(status_code=409, detail="El evento pendiente no coincide")

        # Mapear handlers y ejecutar
        event_handlers = {
            "17": play_cards_off_the_table,
            "18": play_another_victim,
            "20": play_look_into_ashes,
            "22": play_and_then_there_was_one_more,
            "23": play_delay_murderer_escape,
            "24": play_early_train_to_paddington,
        }
        handler = event_handlers.get(event_code)
        if not handler:
            raise HTTPException(status_code=404, detail=f"Evento no encontrado para código {event_code}")

        # Limpiar estado pendiente (si hubiera) y avisar confirmación
        game.event_active = None
        db.commit()

        await manager.broadcast(
            {
                "titulo": "evento_confirmado",
                "datos": {
                    "game_id": game_id,
                },
            },
            str(game_id),
        )

        result = await handler(player_id, game_id, event_card_id, db)
        return {
            "message": result.get("message", "Evento ejecutado"),
            "event_executed": result.get("event_name", handler.__name__),
            "game_id": game_id,
            "player_id": player_id,
            "additional_data": result.get("additional_data", {}),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al confirmar evento: {str(e)}")


async def play_not_so_fast_logic(body: Dict, db) -> Dict:
    """
    Jugar Not So Fast para cancelar el efecto de un evento o de un set.
    Espera:
      - game_id, player_id (quien juega NSF)
      - effect_type: "event" | "detective_set"
      - Si event: event_code (str), actor_player_id (int), event_card_id (opcional)
      - Si detective_set: set_id (int), detective_type (opcional)
    """
    try:
        game_id = int(body["game_id"])
        player_id = int(body["player_id"])
        effect_type = body.get("effect_type")

        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        # Buscar una carta NSF en mano
        nsf_card = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
                Card.card_type == "not_so_fast",
            )
            .first()
        )
        if not nsf_card:
            raise HTTPException(status_code=400, detail="No tienes una carta Not So Fast disponible")

        # Descartar la NSF del cancelador
        max_pos = (
            db.query(Deck.position_discard)
            .filter(Deck.game_id == game_id)
            .order_by(Deck.position_discard.desc())
            .first()
        )
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        nsf_card.player_id = None
        nsf_card.discarded = True
        nsf_deck = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == nsf_card.card_id)
            .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
            .first()
        )
        if nsf_deck:
            nsf_deck.position_regular = None
            nsf_deck.position_draft = None
            nsf_deck.draft = False
            nsf_deck.taken = False
            nsf_deck.discarded = True
            nsf_deck.position_discard = next_pos
        else:
            db.add(
                Deck(
                    game_id=game_id,
                    card_id=nsf_card.card_id,
                    position_regular=None,
                    position_discard=next_pos,
                    discarded=True,
                    taken=False,
                    draft=False,
                )
            )
        next_pos += 1
        
        db.flush()  # asegurar que las queries vean el estado actualizado

        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded.is_(True),
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )
        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards
        ]

        nsf_player_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        nsf_player_remaining_hand = [
            {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
            for c in nsf_player_hand_cards
        ]

        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,  # jugador que jugó la NSF
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": nsf_player_remaining_hand,
                },
            },
            str(game_id),
        )

        if effect_type == "event":
            actor_player_id = int(body["actor_player_id"])
            event_card_id = body.get("event_card_id")

            active = game.event_active or ""
            active_code = None
            is_devious_cancel = False
            
            # Estados de ventana cancelables por NSF (no-pending) -> código de evento
            CANCELABLE_EVENT_STATES = {
                "look_into_ashes": "20",                         # Look Into The Ashes
                "Cards off the table": "17",                     # Cards off the table
                "Another Victim": "18",                          # Another Victim
                "and_then_there_was_one_more": "22",             # And Then There Was One More (elegir secreto)
                "and_then_there_was_one_more_choose_player": "22",  # And Then... (elegir jugador)
                "dead_card_folly": "19",                         # Dead Card Folly (elegir dirección / enviar)
                "card_trade": "21",                              # Card Trade (elegir jugador / enviar)
                "point_your_suspicions": "25",                   # PYS (fase de votación)
                "point_your_suspicions_choose_secret": "25",     # PYS (ganador elige secreto)
                "social_faux_pas_choose_secret": "27", 
                # "Early Train To Paddington": "24",             # sigue por pending_event:24
            }
            
            if active.startswith("pending_event:"):
                try:
                    active_code = active.split(":")[1]  # ej. "23"
                except Exception:
                    raise HTTPException(status_code=409, detail="Estado de evento pendiente inválido")
            elif active in CANCELABLE_EVENT_STATES:
                # Permitir cancelar eventos específicos con NSF
                active_code = CANCELABLE_EVENT_STATES[active]
                if active == "social_faux_pas_choose_secret":
                    is_devious_cancel = True
            else:
                raise HTTPException(status_code=409, detail="No hay un evento pendiente para cancelar")

            # Descartar carta de evento del actor (por id si viene, o por código)
            ev = None
            if not is_devious_cancel:
                if event_card_id is not None:
                    ev = (
                        db.query(Card)
                        .filter(
                            Card.card_id == int(event_card_id),
                            Card.game_id == game_id,
                            Card.player_id == actor_player_id,
                            Card.discarded.is_(False),
                            Card.card_type == "event",
                        )
                        .first()
                    )
                if not ev:
                    ev = (
                        db.query(Card)
                        .filter(
                            Card.game_id == game_id,
                            Card.player_id == actor_player_id,
                            Card.discarded.is_(False),
                            Card.card_type == "event",
                            Card.description == active_code,
                        )
                        .first()
                    )
                if ev:
                    ev.player_id = None
                    ev.discarded = True
                    deck_row = (
                        db.query(Deck)
                        .filter(Deck.game_id == game_id, Deck.card_id == ev.card_id)
                        .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
                        .first()
                    )
                    if deck_row:
                        deck_row.position_regular = None
                        deck_row.position_draft = None
                        deck_row.draft = False
                        deck_row.taken = False
                        deck_row.discarded = True
                        deck_row.position_discard = next_pos
                    else:
                        db.add(
                            Deck(
                                game_id=game_id,
                                card_id=ev.card_id,
                                position_regular=None,
                                position_discard=next_pos,
                                discarded=True,
                                taken=False,
                                draft=False,
                            )
                        )
                    next_pos += 1

            # Limpiar evento activo
            game.event_active = None
            try:
                if active_code == "25":
                    POINT_VOTE_STATE.pop(game_id, None)
            except Exception:
                pass
            db.commit()
            
            # Estado del mazo de descarte (global)
            discarded_cards = (
                db.query(Card)
                .join(Deck, Card.card_id == Deck.card_id)
                .filter(
                    Deck.game_id == game_id,
                    Deck.discarded == True,
                    Deck.position_discard.isnot(None),
                )
                .order_by(Deck.position_discard.asc())
                .all()
            )
            discarded_cards_serializable = [
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "card_type": card.card_type,
                    "description": card.description,
                }
                for card in discarded_cards
            ]

            # Mano del actor del evento (se le quitó la carta de evento)
            if not is_devious_cancel:
                event_player_hand_cards = (
                    db.query(Card)
                    .filter(
                        Card.game_id == game_id,
                        Card.player_id == actor_player_id,
                        Card.discarded.is_(False),
                    )
                    .all()
                )
                event_player_remaining_hand = [
                    {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
                    for c in event_player_hand_cards
                ]
                await manager.broadcast(
                    {
                        "titulo": "jugador_descarta",
                        "datos": {
                            "player_id": actor_player_id,
                            "game_id": game_id,
                            "discarded_cards": discarded_cards_serializable,
                            "remaining_hand": event_player_remaining_hand,
                        },
                    },
                    str(game_id),
                )

            # Único WS minimalista
            await manager.broadcast(
                {"titulo": "not_so_fast_jugada", "datos": {"game_id": game_id, "player_id": player_id}},
                str(game_id),
            )

            return {
                "message": "Evento cancelado por Not So Fast",
                "event_executed": "not_so_fast",
                "game_id": game_id,
                "player_id": player_id,
                "additional_data": {"effect_type": "event", "event_code": active_code, "actor_player_id": actor_player_id},
            }

        elif effect_type == "detective_set":
            set_id = int(body["set_id"])
            detective_set = (
                db.query(Sets)
                .filter(Sets.set_id == set_id, Sets.game_id == game_id)
                .first()
            )
            if not detective_set:
                raise HTTPException(status_code=404, detail="Set no encontrado")

            detective_code = str(detective_set.detective_type)

            # Validar que el set esté en resolución (recién creado)
            detective_names = {
                "7": "Hercule Poirot",
                "8": "Miss Marple",
                "9": "Mr Satterthwaite",
                "10": "Parker Pyne",
                "11": "Lady Eileen Brent",
                "12": "Tommy Beresford",
                "13": "Tuppence Beresford",
                "12_13": "Tommy & Tuppence Beresford",
            }
            expected_active = detective_names.get(detective_code, detective_code)

            game_row = db.query(Game).filter(Game.game_id == game_id).first()
            if detective_set.status != "complete" or game_row.event_active != expected_active:
                raise HTTPException(
                    status_code=409,
                    detail="Solo puedes cancelar un set recién jugado y aún en resolución",
                )

            # No cancelable: set conjunto 12_13
            if detective_code == "12_13":
                raise HTTPException(status_code=400, detail="El set conjunto Tommy & Tuppence no puede cancelarse con Not So Fast")

            owner_id = detective_set.player_id

            if detective_code == "11":
                # Devolver cartas a la mano y eliminar set
                set_cards = db.query(SetCards).filter(SetCards.set_id == detective_set.set_id).all()
                card_ids = [sc.card_id for sc in set_cards]
                cards = db.query(Card).filter(Card.card_id.in_(card_ids)).all()
                for c in cards:
                    c.player_id = owner_id
                    c.discarded = False
                    deck_row = (
                        db.query(Deck)
                        .filter(Deck.game_id == game_id, Deck.card_id == c.card_id)
                        .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
                        .first()
                    )
                    if deck_row:
                        deck_row.taken = True
                        deck_row.draft = False
                        deck_row.discarded = False
                        deck_row.position_regular = None
                        deck_row.position_draft = None
                db.query(SetCards).filter(SetCards.set_id == detective_set.set_id).delete(synchronize_session=False)
                db.delete(detective_set)
                db.flush()
                
                await manager.broadcast(
                    {
                        "titulo": "set_devuelto",
                        "datos": {
                            "game_id": game_id,
                            "removed_set_id": set_id,
                        },
                    },
                    str(game_id),
                )
                
                owner_hand = (
                    db.query(Card)
                    .filter(
                        Card.game_id == game_id,
                        Card.player_id == owner_id,
                        Card.discarded.is_(False),
                    )
                    .all()
                )
                owner_hand_payload = [
                    {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
                    for c in owner_hand
                ]
                await manager.broadcast(
                    {
                        "titulo": "jugador_repone",
                        "datos": {
                            "game_id": game_id,
                            "player_id": owner_id,
                            "new_player_hand": owner_hand_payload,
                        },
                    },
                    str(game_id),
                )
            else:
                # Marcar set como jugado (sin efecto)
                detective_set.status = "played"
                db.flush()

            # Cerrar la ventana en curso
            game_row.event_active = None
            db.commit()

            # Único WS minimalista
            await manager.broadcast(
                {"titulo": "not_so_fast_jugada", "datos": {"game_id": game_id, "player_id": player_id}},
                str(game_id),
            )

            return {
                "message": "Set cancelado por Not So Fast",
                "event_executed": "not_so_fast",
                "game_id": game_id,
                "player_id": player_id,
                "additional_data": {
                    "effect_type": "detective_set",
                    "set_id": set_id,
                    "detective_type": detective_code,
                },
            }

        else:
            raise HTTPException(status_code=400, detail="effect_type inválido")
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al jugar Not So Fast: {str(e)}")

# FUNCIONES PARA CADA EVENTO
async def play_delay_murderer_escape(
    player_id: int, game_id: int, card_id: int, db
) -> Dict:
    """Implementación de la carta Delay The Murderer Escape"""
    try:
        # Obtener la carta de evento
        event_card = (
            db.query(Card)
            .filter(
                Card.card_id == card_id,
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded == False,
            )
            .first()
        )

        if not event_card:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Carta no encontrada"
            )

        # Obtener las últimas 5 cartas del mazo de descarte (las que tienen mayor position_discard)
        discarded_cards_query = (
            db.query(Deck, Card)
            .join(Card, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.desc())
            .limit(5)
        )

        discarded_rows = discarded_cards_query.all()

        if not discarded_rows:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No hay cartas en el mazo de descarte para mover",
            )

        # Calcular cuántas cartas vamos a mover (máximo 5)
        cards_to_move = min(5, len(discarded_rows))
        moved_cards = discarded_rows[:cards_to_move]

        # Obtener la posición más baja actual en el mazo regular para insertar al principio
        min_regular_pos = (
            db.query(Deck.position_regular)
            .filter(Deck.game_id == game_id, Deck.position_regular.isnot(None))
            .order_by(Deck.position_regular.asc())
            .first()
        )

        # Si hay cartas en el mazo regular, necesitamos hacer espacio insertando antes de la primera
        if min_regular_pos and min_regular_pos[0] is not None:
            # Calcular la nueva posición inicial (antes de la posición más baja actual)
            new_start_position = min_regular_pos[0] - cards_to_move

            # Mover todas las cartas existentes hacia abajo para hacer espacio
            existing_regular_cards = (
                db.query(Deck)
                .filter(Deck.game_id == game_id, Deck.position_regular.isnot(None))
                .all()
            )

            for deck_row in existing_regular_cards:
                deck_row.position_regular += cards_to_move

            start_position = new_start_position
        else:
            # Si no hay cartas en el mazo regular, empezar desde 1
            start_position = 1

        # Mover las cartas del descarte al principio del mazo regular
        moved_card_ids = []
        current_position = start_position

        for deck_row, card in moved_cards:
            # Quitar del descarte
            deck_row.discarded = False
            deck_row.position_discard = None
            deck_row.taken = False
            deck_row.draft = False

            # Agregar al principio del mazo regular
            deck_row.position_regular = current_position

            # Actualizar el estado de la carta
            card.discarded = False
            card.player_id = None

            moved_card_ids.append(card.card_id)
            current_position += 1

        # Eliminar la carta de evento del juego completamente
        # Primero eliminar cualquier referencia en Deck
        event_deck_row = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == card_id)
            .first()
        )

        if event_deck_row:
            db.delete(event_deck_row)

        event_id = event_card.card_id
        description = (
            event_card.description if event_card else "Carta de evento no encontrada"
        )
        # Luego eliminar la carta misma
        db.delete(event_card)

        db.commit()

        # Obtener información actualizada para el broadcast
        # Mano actualizada del jugador
        player_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
            )
            .all()
        )

        player_remaining_hand = [
            {
                "card_id": c.card_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in player_hand_cards
        ]

        # Cartas descartadas actualizadas
        discarded_cards_after = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards_after
        ]

        # Información del mazo regular actualizado
        regular_cards_count = (
            db.query(Deck)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == False,
                Deck.taken == False,
                Deck.draft == False,
                Deck.position_regular.isnot(None),
            )
            .count()
        )

        # Broadcast del resultado
        await manager.broadcast(
            {
                "titulo": "evento_jugado",
                "datos": {
                    "game_id": game_id,
                    "player_id": player_id,
                    "event_id": event_id,
                    "event_name": "delay_murderer_escape",
                    "description": description,
                },
            },
            str(game_id),
        )

        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": player_remaining_hand,
                },
            },
            str(game_id),
        )

        return {
            "event_name": "delay_murderer_escape",
            "message": f"Delay The Murderer Escape: Se movieron {cards_to_move} cartas del descarte al principio del mazo regular",
            "additional_data": {
                "moved_card_count": cards_to_move,
                "moved_card_ids": moved_card_ids,
                "remaining_discarded": len(discarded_cards_after),
                "remaining_regular": regular_cards_count,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al jugar Delay The Murderer Escape: {str(e)}",
        )

async def play_another_victim(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Another Victim: Roba un set completo de otro jugador y ejecuta su efecto
    """
    try:
        card = (
            db.query(Card)
            .filter(
                Card.card_id == card_id,
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded == False,
            )
            .first()
        )

        if not card:
            raise HTTPException(status_code=404, detail="Carta no encontrada")

        # Obtener todos los sets completos de otros jugadores
        sets = (
            db.query(Sets)
            .filter(
                Sets.game_id == game_id,
                Sets.player_id != player_id,
                Sets.status == "played",
            )
            .all()
        )

        if not sets:
            return {
                "event_name": "another_victim",
                "message": "No hay sets disponibles para robar",
                "additional_data": {},
            }

        # Preparar la lista de sets para enviar al frontend
        sets_payload = []
        for s in sets:
            # Obtener las cartas del set para mostrar información
            set_cards = db.query(SetCards).filter(SetCards.set_id == s.set_id).all()
            card_ids = [sc.card_id for sc in set_cards]
            cards = db.query(Card).filter(Card.card_id.in_(card_ids)).all()
            detective_name = {
                "7": "Hercule Poirot",
                "8": "Miss Marple",
                "9": "Mr Satterthwaite",
                "10": "Parker Pyne",
                "11": "Lady Eileen Brent",
                "12": "Tommy Beresford",
                "13": "Tuppence Beresford",
                "12_13": "Tommy & Tuppence Beresford",
            }.get(s.detective_type, s.detective_type)

            sets_payload.append(
                {
                    "set_id": s.set_id,
                    "detective_type": s.detective_type,
                    "detective_name": detective_name,
                    "owner_player_id": s.player_id,
                    "owner_player_name": db.query(Player)
                    .filter(Player.player_id == s.player_id)
                    .first()
                    .name,
                    "cards": [
                        {"card_id": c.card_id, "description": c.description}
                        for c in cards
                    ],
                }
            )

        game = db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = "Another Victim"
        db.commit()

        await _discard_event_card(game_id, card_id, db)

        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )
        actor_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        actor_remaining_hand = [
            {
                "card_id": c.card_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in actor_hand_cards
        ]

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards
        ]

        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": actor_remaining_hand,
                },
            },
            str(game_id),
        )

        # Enviar WebSocket para que el jugador elija un set
        await manager.broadcast({
            "titulo": "elegir_set",
            "datos": {
                "game_id": game_id,
                "event_name": game.event_active,
                "actor_player_id": player_id,
                "card_id": card_id,
                "event_type": "another_victim",
                "sets": sets_payload
            }
        }, str(game_id))

        return {
            "event_name": "another_victim",
            "message": "Elige un set para robar",
            "additional_data": {
                "game_id": game_id,
                "player_id": player_id,
                "event_name": "another_victim",
                "action_type": "choose_set",
                "card_id": card_id,
            },
        }

    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error en Another Victim: {str(e)}",
        )

async def choose_set_event_logic(choose_data: Dict, db) -> Dict:
    """
    Procesa la elección de set para Another Victim y para agregar carta a set
    """
    try:
        # Normalizar tipos
        player_id = int(choose_data["player_id"])
        game_id = int(choose_data["game_id"])
        set_id = int(choose_data["set_id"])
        event_type = choose_data.get("event_type", "another_victim")

        # Mapeos locales para evitar repetición
        detective_names = {
            "7": "Hercule Poirot",
            "8": "Miss Marple",
            "9": "Mr Satterthwaite",
            "10": "Parker Pyne",
            "11": "Lady Eileen Brent",
            "12": "Tommy Beresford",
            "13": "Tuppence Beresford",
            "12_13": "Tommy & Tuppence Beresford",
        }
        choose_secret_codes = {"7", "8", "10"}
        choose_player_codes = {"9", "11", "12", "13", "12_13"}
        
        if event_type == "another_victim":
            # Validar que el set existe y es de otro jugador
            detective_set = db.query(Sets).filter(
                Sets.set_id == set_id,
                Sets.game_id == game_id,
                Sets.player_id != player_id,
                Sets.status == "played"
            ).first()

            if not detective_set:
                raise HTTPException(status_code=404, detail="Set no encontrado o no disponible")

            # Transferir el set al jugador actual
            detective_set.status = "complete"
            original_owner = detective_set.player_id
            detective_set.player_id = player_id
            db.flush()

            # Obtener todos los sets en juego
            all_sets = db.query(Sets).filter(Sets.game_id == game_id).all()
            all_sets_payload = []
            for s in all_sets:
                set_cards = db.query(SetCards).filter(SetCards.set_id == s.set_id).all()
                card_ids = [sc.card_id for sc in set_cards]
                cards = db.query(Card).filter(Card.card_id.in_(card_ids)).all()
                all_sets_payload.append({
                    "set_id": s.set_id,
                    "detective_type": s.detective_type,
                    "owner_player_id": s.player_id,
                    "status": s.status,
                    "cards": [{"card_id": c.card_id, "description": c.description} for c in cards]
                })

            await manager.broadcast({
                "titulo": "set_robado",
                "datos": {
                    "game_id": game_id,
                    "set_id": detective_set.set_id,
                    "original_owner": original_owner,
                    "new_owner": detective_set.player_id,
                    "sets": all_sets_payload
                }
            }, str(game_id))

            # Determinar el tipo de acción del set
            detective_code = str(detective_set.detective_type)
            if detective_code in choose_secret_codes:
                action_type = "elegir_secreto_set"
            elif detective_code in choose_player_codes:
                action_type = "elegir_jugador_set"
            else:
                raise HTTPException(status_code=400, detail="Tipo de acción desconocido")

            detective_name = detective_names.get(detective_code, detective_code)

            # Actualizar el evento activo en la partida
            game = db.query(Game).filter(Game.game_id == game_id).first()
            game.event_active = detective_name
            db.commit()

            # Enviar WebSocket para que el jugador realice la acción correspondiente
            if action_type == "elegir_jugador_set":
                players = db.query(Player).filter(
                    Player.game_id == game_id,
                    Player.player_id != player_id
                ).all()
                players_payload = [{"player_id": p.player_id, "name": p.name} for p in players]
                ws_payload = {
                    "titulo": action_type,
                    "datos": {
                        "game_id": game_id,
                        "action_name": action_type,
                        "actor_player_id": player_id,
                        "set_id": detective_set.set_id,
                        "set_name": detective_name,
                        "players": players_payload
                    }
                }
            else:
                secrets = db.query(Secret).filter(Secret.game_id == game_id).all()
                ws_payload = {
                    "titulo": action_type,
                    "datos": {
                        "game_id": game_id,
                        "action_name": action_type,
                        "actor_player_id": player_id,
                        "set_id": detective_set.set_id,
                        "set_name": detective_name,
                        "secrets": [
                            {"secret_id": s.secret_id, "description": s.description, "player_id": s.player_id, "revealed": s.revealed}
                            for s in secrets
                        ]
                    }
                }

            await manager.broadcast(jsonable_encoder(ws_payload), str(game_id))

            return {
                "message": f"Set de {detective_name} robado - Elige objetivo",
                "event_executed": "another_victim",
                "game_id": game_id,
                "player_id": player_id,
                "additional_data": {
                    "set_id": detective_set.set_id,
                    "detective_type": detective_name,
                    "action_type": action_type,
                    "original_owner": original_owner
                }
            }

        elif event_type == "add_card_to_set":
            try:
                card_id = int(choose_data["card_id"])

                # Validaciones básicas y de turno
                game = db.query(Game).filter(Game.game_id == game_id).first()
                if not game:
                    raise HTTPException(status_code=404, detail="Partida no encontrada")
                if game.turn_player_id != player_id:
                    raise HTTPException(status_code=400, detail="No es tu turno")

                # Entidades
                detective_set = db.query(Sets).filter(Sets.set_id == set_id, Sets.game_id == game_id).first()
                if not detective_set:
                    raise HTTPException(status_code=404, detail="Set no encontrado")

                card = db.query(Card).filter(
                    Card.card_id == card_id,
                    Card.player_id == player_id,
                    Card.game_id == game_id,
                    Card.discarded.is_(False),
                    Card.card_type == "detective",
                ).first()
                if not card:
                    raise HTTPException(status_code=404, detail="Carta no válida para agregar")

                desc = str(card.description)
                
                if desc == "14":
                    raise HTTPException(status_code=400, detail="Harley Quin no puede agregarse a sets existentes")

                # Permitir Ariadne (15) en cualquier set disponible en la mesa (sin restricciones de dueño ni match)
                if desc != "15":
                    # Para otras cartas detective, mantener restricciones originales
                    if detective_set.player_id != player_id:
                        raise HTTPException(status_code=400, detail="Solo puedes extender tus propios sets con cartas originales")
                    set_code = str(detective_set.detective_type)
                    valid_match = (
                        (desc == set_code) or
                        ({desc, set_code} == {"12", "13"}) or
                        (set_code == "12_13" and desc in {"12", "13"})
                    )
                    if not valid_match:
                        raise HTTPException(status_code=400, detail="La carta no coincide con el detective del set")

                # Mover la carta al set (sale de la mano)
                db.add(SetCards(set_id=detective_set.set_id, card_id=card.card_id))
                card.player_id = None

                # Reflejo en Deck
                deck_row = (
                    db.query(Deck)
                    .filter(Deck.game_id == game_id, Deck.card_id == card.card_id)
                    .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
                    .first()
                )
                if deck_row:
                    deck_row.taken = True
                    deck_row.draft = False
                    deck_row.discarded = False
                    deck_row.position_regular = None
                    deck_row.position_draft = None

                # Dejar el set en "complete" y preparar siguiente acción
                detective_set.status = "complete"
                db.flush()

                # Payload del set actualizado
                set_cards = db.query(SetCards).filter(SetCards.set_id == detective_set.set_id).all()
                sc_ids = [sc.card_id for sc in set_cards]
                cards_in_set = db.query(Card).filter(Card.card_id.in_(sc_ids)).all()
                set_cards_payload = [{"card_id": c.card_id, "description": c.description, "card_type": c.card_type} for c in cards_in_set]

                # Siguiente acción
                if desc == "15":
                    owner_id = detective_set.player_id
                    secrets = db.query(Secret).filter(
                        Secret.game_id == game_id,
                        Secret.player_id == owner_id,
                        Secret.revealed.is_(False)
                    ).all()
                    next_ws = {
                        "titulo": "elegir_secreto_set",
                        "datos": {
                            "game_id": game_id,
                            "action_name": "elegir_secreto_ariadne",
                            "actor_player_id": player_id,
                            "set_id": detective_set.set_id,
                            "set_name": "Ariadne Oliver",
                            "target_player_id": owner_id,
                            "secrets": [
                                {"secret_id": s.secret_id, "description": s.description, "player_id": s.player_id, "revealed": s.revealed}
                                for s in secrets
                            ]
                        }
                    }
                    game.event_active = "Ariadne Oliver"
                    set_name_to_broadcast = "Ariadne Oliver"
                else:
                    detective_code = str(detective_set.detective_type)
                    detective_name = detective_names.get(detective_code, detective_code)
                    if detective_code in choose_secret_codes:
                        secrets = db.query(Secret).filter(Secret.game_id == game_id).all()
                        next_ws = {
                            "titulo": "elegir_secreto_set",
                            "datos": {
                                "game_id": game_id,
                                "action_name": "elegir_secreto_set",
                                "actor_player_id": player_id,
                                "set_id": detective_set.set_id,
                                "set_name": detective_name,
                                "secrets": [
                                    {"secret_id": s.secret_id, "description": s.description, "player_id": s.player_id, "revealed": s.revealed}
                                    for s in secrets
                                ]
                            }
                        }
                    else:
                        players = db.query(Player).filter(Player.game_id == game_id, Player.player_id != player_id).all()
                        next_ws = {
                            "titulo": "elegir_jugador_set",
                            "datos": {
                                "game_id": game_id,
                                "action_name": "elegir_jugador_set",
                                "actor_player_id": player_id,
                                "set_id": detective_set.set_id,
                                "set_name": detective_name,
                                "players": [{"player_id": p.player_id, "name": p.name} for p in players]
                            }
                        }
                    game.event_active = detective_name
                    set_name_to_broadcast = detective_name

                db.commit()

                # Broadcast del set actualizado + siguiente acción
                await manager.broadcast({
                    "titulo": "set_actualizado",
                    "datos": {
                        "game_id": game_id,
                        "set_id": detective_set.set_id,
                        "set_name": set_name_to_broadcast,
                        "owner_player_id": detective_set.player_id,
                        "set_cards": set_cards_payload
                    }
                }, str(game_id))
                await manager.broadcast(jsonable_encoder(next_ws), str(game_id))

                # Mano restante del actor
                remaining = db.query(Card).filter(
                    Card.game_id == game_id, Card.player_id == player_id, Card.discarded.is_(False)
                ).all()
                remaining_payload = [{"card_id": c.card_id, "card_type": c.card_type, "description": c.description} for c in remaining]

                return {
                    "message": "Carta agregada al set",
                    "event_executed": "detective_set_extended",
                    "game_id": game_id,
                    "player_id": player_id,
                    "additional_data": {
                        "set_id": detective_set.set_id,
                        "set_cards": set_cards_payload,
                        "remaining_hand": remaining_payload
                    }
                }
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                raise HTTPException(status_code=500, detail=f"Error al agregar carta al set: {str(e)}")
        else:
            raise HTTPException(status_code=400, detail=f"event_type no soportado: {event_type}")

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al elegir set: {str(e)}")

async def play_and_then_there_was_one_more(
    player_id: int, game_id: int, card_id: int, db
) -> Dict:
    """Implementación de la carta And Then There Was One More"""
    try:
        # Obtener la partida y validar
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        # Obtener todos los secretos revelados válidos (excluyendo asesino/complice)
        revealed_secrets = (
            db.query(Secret)
            .filter(
                Secret.game_id == game_id,
                Secret.revealed == True,
                Secret.description.notin_(["3", "4"]),
            )
            .all()
        )

        if not revealed_secrets:
            raise HTTPException(
                status_code=400, detail="No hay secretos revelados para seleccionar"
            )

        # Preparar payload de secretos disponibles
        secrets_payload = [
            {
                "secret_id": s.secret_id,
                "description": s.description,
                "player_id": s.player_id,
                "revealed": s.revealed,
            }
            for s in revealed_secrets
        ]

        # Marcar evento activo
        game.event_active = "and_then_there_was_one_more"
        db.commit()

        # Enviar WebSocket para elegir secreto
        await manager.broadcast(
            {
                "titulo": "elegir_secreto_evento",
                "datos": {
                    "game_id": game_id,
                    "event_name": game.event_active,
                    "actor_player_id": player_id,
                    "event_card_id": card_id,
                    "secrets": secrets_payload,
                },
            },
            str(game_id),
        )

        return {
            "event_name": "and_then_there_was_one_more",
            "message": "Elige un secreto revelado para ocultar y reassignar",
            "additional_data": {"available_secrets": secrets_payload},
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Error al jugar And Then There Was One More: {str(e)}",
        )

async def _apply_and_then_there_was_one_more(
    player_id: int,
    game_id: int,
    secret_id: int,
    target_player_id: int,
    event_card_id: int,
    db,
) -> Dict:
    """Aplica el efecto completo de And Then There Was One More"""
    try:
        # Obtener el secreto
        secret = (
            db.query(Secret)
            .filter(Secret.secret_id == secret_id, Secret.game_id == game_id)
            .first()
        )

        if not secret:
            raise HTTPException(status_code=404, detail="Secreto no encontrado")

        # Guardar jugador original para verificar desgracia social
        original_player_id = secret.player_id

        # Aplicar efecto: ocultar y reassignar secreto
        secret.revealed = False
        secret.player_id = target_player_id

        # Descarta la carta de evento
        event_card = (
            db.query(Card)
            .filter(Card.card_id == event_card_id, Card.game_id == game_id)
            .first()
        )

        if event_card:
            event_card.discarded = True
            event_card.player_id = None

            # Registrar descarte en Deck
            max_pos = (
                db.query(Deck.position_discard)
                .filter(Deck.game_id == game_id)
                .order_by(Deck.position_discard.desc())
                .first()
            )

            next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

            deck_row = (
                db.query(Deck)
                .filter(Deck.game_id == game_id, Deck.card_id == event_card_id)
                .first()
            )

            if deck_row:
                deck_row.position_regular = None
                deck_row.position_draft = None
                deck_row.draft = False
                deck_row.taken = False
                deck_row.discarded = True
                deck_row.position_discard = next_pos
            else:
                db.add(
                    Deck(
                        game_id=game_id,
                        card_id=event_card_id,
                        position_discard=next_pos,
                        discarded=True,
                    )
                )

        db.commit()

        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards
        ]

        actor_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        actor_remaining_hand = [
            {
                "card_id": c.card_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in actor_hand_cards
        ]

        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": actor_remaining_hand,
                },
            },
            str(game_id),
        )

        # Obtener información actualizada para broadcast
        updated_secrets = db.query(Secret).filter(Secret.game_id == game_id).all()
        secrets_payload = [
            {"secret_id": s.secret_id, "player_id": s.player_id, "revealed": s.revealed}
            for s in updated_secrets
        ]

        game = db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = None
        db.commit()

        # Broadcast de actualización
        await manager.broadcast(
            {
                "titulo": "robar_secreto_evento",
                "datos": {"game_id": game_id, "secrets": secrets_payload},
            },
            str(game_id),
        )

        # Broadcast de desgracia social para original y target
        await _broadcast_social_disgrace(
            db, game_id, [original_player_id, target_player_id]
        )

        # Limpiar evento activo

        return {
            "message": "And Then There Was One More completado exitosamente",
            "event_executed": "and_then_there_was_one_more",
            "game_id": game_id,
            "player_id": player_id,
            "secret_id": secret_id,
            "original_player_id": original_player_id,
            "target_player_id": target_player_id,
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Error al aplicar And Then There Was One More: {str(e)}",
        )

async def play_early_train_to_paddington(
    player_id: int, game_id: int, card_id: int, db
) -> Dict:
    try:
        # Notificar al front que debe elegir un jugador objetivo
        game = db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = "Early Train To Paddington"
        db.commit()

        # 1) Calcular siguiente posición de descarte
        max_pos = (
            db.query(Deck.position_discard)
            .filter(Deck.game_id == game_id)
            .order_by(Deck.position_discard.desc())
            .first()
        )
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        # 2) Tomar hasta 6 cartas del mazo regular (no tomadas, no en draft, no descartadas)
        top_rows = (
            db.query(Deck, Card)
            .join(Card, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded.is_(False),
                Deck.taken.is_(False),
                Deck.draft.is_(False),
                Deck.position_regular.isnot(None),
            )
            .order_by(Deck.position_regular.asc())
            .limit(6)
            .all()
        )

        moved_count = 0
        for d, c in top_rows:
            # Mover al mazo de descarte
            d.position_regular = None
            d.position_discard = next_pos
            d.discarded = True
            d.taken = False
            d.draft = False
            # Marcar la carta como descartada (aunque no estuviera en mano)
            c.discarded = True
            next_pos += 1
            moved_count += 1

        db.commit()

        # Obtener todas las cartas descartadas del jugador desde la base de datos
        discarded_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None),
            )
            .order_by(Deck.position_discard.asc())
            .all()
        )

        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description,
            }
            for card in discarded_cards
        ]

        # 3) Eliminar la carta de evento del juego (no va al descarte)
        ev = (
            db.query(Card)
            .filter(Card.card_id == card_id, Card.game_id == game_id)
            .first()
        )

        description = ev.description if ev else "Carta de evento no encontrada"

        if ev:
            event_id = ev.card_id
            ev_deck = (
                db.query(Deck)
                .filter(Deck.game_id == game_id, Deck.card_id == ev.card_id)
                .first()
            )
            if ev_deck:
                db.delete(ev_deck)
            db.delete(ev)
            db.flush()

        # 6) Mano del player (ya sin la carta de evento)
        player_hand_cards = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.player_id == player_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        player_remaining_hand = [
            {
                "card_id": c.card_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in player_hand_cards
        ]

        game = db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = None
        db.commit()

        await manager.broadcast(
            {
                "titulo": "evento_jugado",
                "datos": {
                    "game_id": game_id,
                    "player_id": player_id,
                    "event_id": event_id,
                    "event_name": "early_train_to_paddington",
                    "description": description,
                },
            },
            str(game_id),
        )

        await manager.broadcast(
            {
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": player_remaining_hand,
                },
            },
            str(game_id),
        )

        return {
            "message": f"Early Train To Paddington",
            "event_executed": "early_train_to_paddington",
            "game_id": game_id,
            "player_id": player_id,
            "additional_data": {
                "event_name": "Early Train To Paddington",
                "discarded_cards": discarded_cards_serializable,
                "remaining_hand": player_remaining_hand,
            },
        }

    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al jugar la carta: {str(e)}"
        )

async def play_cards_off_the_table(
    player_id: int, game_id: int, card_id: int, db
) -> Dict:
    # Notificar al front que debe elegir un jugador objetivo
    game = db.query(Game).filter(Game.game_id == game_id).first()
    game.event_active = "Cards off the table"
    db.commit()

    # Obtener todos los jugadores de la partida
    players = (
        db.query(Player)
        .filter(
            Player.game_id == game_id,
            Player.player_id != player_id,  # Excluir al jugador actual
        )
        .all()
    )
    players_payload = [{"player_id": p.player_id, "name": p.name} for p in players]

    await manager.broadcast(
        {
            "titulo": "elegir_jugador_evento",
            "datos": {
                "game_id": game_id,
                "event_name": game.event_active,
                "actor_player_id": player_id,
                "players": players_payload,
            },
        },
        str(game_id),
    )

    return {
        "event_name": "cards_off_the_table",
        "message": "Elige jugador objetivo para descartar sus 'not_so_fast'",
        "additional_data": {
            "game_id": game_id,
            "player_id": player_id,
            "action_type": "choose_player",
            "event_card_id": card_id,
        },
    }

async def _apply_cards_off_the_table(
    player_id: int, game_id: int, target_player_id: int, event_card_id: int | None, db
) -> Dict:
    """
    Descarta todas las cartas 'not_so_fast' del jugador objetivo y luego descarta la carta de evento del actor.
    Actualiza el mazo de descarte (Deck) sin crear duplicados.
    """
    # 1) Buscar cartas 'not_so_fast' en mano del objetivo
    nsf_cards = (
        db.query(Card)
        .filter(
            Card.game_id == game_id,
            Card.player_id == target_player_id,
            Card.discarded.is_(False),
            Card.card_type == "not_so_fast",
        )
        .all()
    )

    # 2) Calcular siguiente posición de descarte (una sola vez)
    max_pos = (
        db.query(Deck.position_discard)
        .filter(Deck.game_id == game_id)
        .order_by(Deck.position_discard.desc())
        .first()
    )
    next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

    # 3) Descartar not_so_fast del objetivo y reflejar en Deck
    discarded_ids = []
    for c in nsf_cards:
        c.discarded = True
        c.player_id = None
        discarded_ids.append(c.card_id)

        deck_row = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == c.card_id)
            .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
            .first()
        )
        if deck_row:
            deck_row.position_regular = None
            deck_row.position_draft = None
            deck_row.draft = False
            deck_row.taken = False
            deck_row.discarded = True
            deck_row.position_discard = next_pos
        else:
            db.add(
                Deck(
                    game_id=game_id,
                    card_id=c.card_id,
                    position_regular=None,
                    position_discard=next_pos,
                    discarded=True,
                    taken=False,
                    draft=False,
                )
            )
        next_pos += 1

    # 4) Descartar la carta de evento del actor al final del efecto
    if event_card_id is not None:
        ev = (
            db.query(Card)
            .filter(
                Card.card_id == event_card_id,
                Card.game_id == game_id,
                Card.discarded.is_(False),
            )
            .first()
        )
        # Si no se encuentra por id, intentar por tipo/desc aún en mano del actor
        if not ev:
            ev = (
                db.query(Card)
                .filter(
                    Card.game_id == game_id,
                    Card.player_id == player_id,
                    Card.discarded.is_(False),
                    Card.card_type == "event",
                    Card.description == "17",
                )
                .first()
            )
        if ev:
            ev.discarded = True
            ev.player_id = None
            deck_row = (
                db.query(Deck)
                .filter(Deck.game_id == game_id, Deck.card_id == ev.card_id)
                .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
                .first()
            )
            if deck_row:
                deck_row.position_regular = None
                deck_row.position_draft = None
                deck_row.draft = False
                deck_row.taken = False
                deck_row.discarded = True
                deck_row.position_discard = next_pos
            else:
                db.add(
                    Deck(
                        game_id=game_id,
                        card_id=ev.card_id,
                        position_regular=None,
                        position_discard=next_pos,
                        discarded=True,
                        taken=False,
                        draft=False,
                    )
                )
            next_pos += 1

    db.commit()

    # 5) Mano restante del objetivo
    target_remaining = (
        db.query(Card)
        .filter(
            Card.game_id == game_id,
            Card.player_id == target_player_id,
            Card.discarded.is_(False),
        )
        .all()
    )
    target_remaining_payload = [
        {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
        for c in target_remaining
    ]

    # 6) Mano del actor (ya sin la carta de evento)
    actor_hand_cards = (
        db.query(Card)
        .filter(
            Card.game_id == game_id,
            Card.player_id == player_id,
            Card.discarded.is_(False),
        )
        .all()
    )
    actor_remaining_hand = [
        {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
        for c in actor_hand_cards
    ]

    # 7) Notificar resultado
    # Obtener todas las cartas descartadas del jugador desde la base de datos
    discarded_cards = (
        db.query(Card)
        .join(Deck, Card.card_id == Deck.card_id)
        .filter(
            Deck.game_id == game_id,
            Deck.discarded == True,
            Deck.position_discard.isnot(None),
        )
        .order_by(Deck.position_discard.asc())
        .all()
    )

    discarded_cards_serializable = [
        {
            "card_id": card.card_id,
            "game_id": card.game_id,
            "card_type": card.card_type,
            "description": card.description,
        }
        for card in discarded_cards
    ]

    game = db.query(Game).filter(Game.game_id == game_id).first()
    game.event_active = None
    db.commit()

    await manager.broadcast(
        {
            "titulo": "jugador_descarta",
            "datos": {
                "player_id": player_id,
                "game_id": game_id,
                "discarded_cards": discarded_cards_serializable,
                "remaining_hand": actor_remaining_hand,
            },
        },
        str(game_id),
    )

    await manager.broadcast(
        {
            "titulo": "jugador_descarta",
            "datos": {
                "player_id": target_player_id,
                "game_id": game_id,
                "discarded_cards": discarded_cards_serializable,
                "remaining_hand": target_remaining_payload,
            },
        },
        str(game_id),
    )

    return {
        "event_executed": "cards off the table",
        "game_id": game_id,
        "player_id": player_id,
        "target_player_id": target_player_id,
        "discarded_count": len(discarded_ids),
        "discarded_card_ids": discarded_ids,
        "target_remaining_hand": target_remaining_payload,
        "actor_remaining_hand": actor_remaining_hand,
    }

async def play_look_into_ashes(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Look Into Ashes: Muestra las primeras 5 cartas del mazo de descarte
    """
    try:
        # Validar carta
        card = (
            db.query(Card)
            .filter(
                Card.card_id == card_id,
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded == False,
            )
            .first()
        )

        if not card:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Carta no encontrada"
            )

        # Usar servicio modular
        card_selection_service = CardSelectionService(db)
        selection_data = await card_selection_service.prepare_card_selection(
            game_id=game_id, player_id=player_id, event_name="look_into_ashes", limit=5, event_card_id=card_id,
        )
        selection_data["event_card_id"] = card_id

        # Descarta la carta de evento

        return {
            "event_name": "look_into_ashes",
            "message": "Selecciona una carta del mazo de descarte",
            "additional_data": selection_data,
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error en Look Into Ashes: {str(e)}",
        )
        
async def play_dead_card_folly(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Dead Card Folly:
    - El actor elige dirección (izquierda = turnos menores, derecha = turnos mayores).
    - Luego cada jugador elige una carta y la envía al vecino según la dirección.
    - El envío real lo hace enviar_carta_logic.
    """
    # Validar carta del actor
    card = db.query(Card).filter(
        Card.card_id == card_id,
        Card.player_id == player_id,
        Card.game_id == game_id,
        Card.discarded.is_(False),
        Card.card_type == "event",
        Card.description == "19",
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Carta Dead Card Folly no encontrada")

    game = db.query(Game).filter(Game.game_id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    # Marcar evento activo
    game.event_active = "dead_card_folly"
    db.commit()

    # Avisar al front que debe elegirse la dirección
    await manager.broadcast({
        "titulo": "elegir_direccion_evento",
        "datos": {
            "game_id": game_id,
            "event_name": game.event_active,
            "actor_player_id": player_id,
            "event_card_id": card_id,
            "directions": ["left", "right"]
        }
    }, str(game_id))

    return {
        "event_name": "dead_card_folly",
        "message": "Elegir dirección para el intercambio (left/right)",
        "additional_data": {
            "event_card_id": card_id,
            "directions": ["left", "right"]
        }
    }

async def choose_direction_event_logic(choose_data: Dict, db) -> Dict:
    """
    Aplica la dirección para Dead Card Folly y anuncia los emparejamientos.
    Body esperado: { "player_id", "game_id", "event_card_id", "direction": "left"|"right" }
    """
    player_id = int(choose_data["player_id"])
    game_id = int(choose_data["game_id"])
    event_card_id = int(choose_data["event_card_id"])
    direction = choose_data.get("direction")
    if direction not in ("left", "right"):
        raise HTTPException(status_code=400, detail="Dirección inválida (left/right)")

    game = db.query(Game).filter(Game.game_id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    # Emparejar vecinos por orden de turno
    order = get_turn_order(game_id, db)
    
    pairs = []  
    n = len(order)
    for i, pid in enumerate(order):
        if direction == "left":
            # izquierda = turnos menores => vecino anterior
            to_idx = (i - 1) % n
        else:
            # derecha = turnos mayores => vecino siguiente
            to_idx = (i + 1) % n
        pairs.append({"from_player_id": pid, "to_player_id": order[to_idx]})

    # Anunciar siguiente paso con manos por jugador
    card_selection_service = CardSelectionService(db)
    await card_selection_service.prepare_hand_selection_for_folly(
        game_id=game_id,
        pairs=pairs,
        event_card_id=event_card_id,
        direction=direction
    )

    return {
        "message": "Dirección aplicada. Jugadores deben elegir carta para enviar",
        "event_executed": "dead_card_folly",
        "game_id": game_id,
        "player_id": player_id,
        "additional_data": {"pairs": pairs, "direction": direction}
    }

async def play_card_trade(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Card Trade:
    - El actor elige un jugador objetivo (no puede ser él).
    - Luego ambos eligen una carta y llaman enviar_carta para completar el intercambio.
    """
    # Validar carta del actor
    card = db.query(Card).filter(
        Card.card_id == card_id,
        Card.player_id == player_id,
        Card.game_id == game_id,
        Card.discarded.is_(False),
        Card.card_type == "event",
        Card.description == "21",
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Carta Card Trade no encontrada")

    game = db.query(Game).filter(Game.game_id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Partida no encontrada")

    # Marcar evento activo
    game.event_active = "card_trade"
    db.commit()

    # Reusar el flujo de elegir jugador
    players = db.query(Player).filter(
        Player.game_id == game_id,
        Player.player_id != player_id
    ).all()
    players_payload = [{"player_id": p.player_id, "name": p.name} for p in players]

    await manager.broadcast({
        "titulo": "elegir_jugador_evento",
        "datos": {
            "game_id": game_id,
            "event_name": game.event_active,
            "actor_player_id": player_id,
            "event_card_id": card_id,
            "players": players_payload
        }
    }, str(game_id))

    return {
        "event_name": "card_trade",
        "message": "Elige un jugador para intercambiar cartas",
        "additional_data": {
            "event_card_id": card_id,
            "players": players_payload
        }
    }

async def play_point_your_suspicions(player_id: int, game_id: int, card_id: int, db) -> Dict:
    """
    Point Your Suspicions (desc '25'):
    - Inicia votación: todos los jugadores votan a quién creen que es el asesino, vía /elegir_jugador_evento.
    - Se cuentan votos; el más votado debe revelar un secreto a elección vía /elegir_secreto_evento.
    - En empate, gana el elegido por quien jugó la carta.
    """
    try:
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        # Bloquear la partida hasta finalizar el evento
        game.event_active = "point_your_suspicions"
        db.commit()

        # Inicializar estado de votación
        POINT_VOTE_STATE[game_id] = {
            "initiator_id": player_id,
            "event_card_id": card_id,
            "votes": {},  # voter_id -> target_player_id
        }

        # Todos los jugadores de la partida (votan todos)
        players = db.query(Player).filter(Player.game_id == game_id).all()
        players_payload = [{"player_id": p.player_id, "name": p.name} for p in players]

        # Enviar una invitación de voto por jugador (actor_player_id = el que debe votar)
        # SeleccionarJugadorEvento abre solo cuando myPlayerID == actor_player_id
        for p in players:
            await manager.broadcast(
                {
                    "titulo": "elegir_jugador_evento",
                    "datos": {
                        "game_id": game_id,
                        "event_name": "point_your_suspicions",
                        "actor_player_id": p.player_id,  # para que vote "p"
                        "event_card_id": card_id,
                        "players": players_payload,  # opcional, UI ya tiene players
                    },
                },
                str(game_id),
            )

        return {
            "event_name": "point_your_suspicions",
            "message": "Votación iniciada: todos deben elegir a quién creen que es el asesino",
            "additional_data": {"voters": [p["player_id"] for p in players_payload]},
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al iniciar Point Your Suspicions: {str(e)}"
        )
    
# Funciones auxiliares
def create_secrets_for_game(game_id: int, db) -> None:
    secrets: list[Secret] = []

    secrets.append(
        Secret(
            game_id=game_id,
            player_id=None,
            card_type="Secreto",
            description=f"3",
            revealed=False,
        )
    )

    player_count = db.query(Player).filter(Player.game_id == game_id).count()
    if player_count == 2:
        for i in range(5):
            secrets.append(
                Secret(
                    game_id=game_id,
                    player_id=None,
                    card_type="Secreto",
                    description=f"6",
                    revealed=False,
                )
            )
    elif player_count == 3:
        for i in range(8):
            secrets.append(
                Secret(
                    game_id=game_id,
                    player_id=None,
                    card_type="Secreto",
                    description=f"6",
                    revealed=False,
                )
            )
    elif player_count == 4:
        for i in range(11):
            secrets.append(
                Secret(
                    game_id=game_id,
                    player_id=None,
                    card_type="Secreto",
                    description=f"6",
                    revealed=False,
                )
            )
    elif player_count == 5:
        for i in range(13):
            secrets.append(
                Secret(
                    game_id=game_id,
                    player_id=None,
                    card_type="Secreto",
                    description=f"6",
                    revealed=False,
                )
            )
        secrets.append(
            Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"4",
                revealed=False,
            )
        )
    else:
        for i in range(16):
            secrets.append(
                Secret(
                    game_id=game_id,
                    player_id=None,
                    card_type="Secreto",
                    description=f"6",
                    revealed=False,
                )
            )
        secrets.append(
            Secret(
                game_id=game_id,
                player_id=None,
                card_type="Secreto",
                description=f"4",
                revealed=False,
            )
        )

    random.shuffle(secrets)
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
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"14",
                discarded=False,
            )
        )
    # Adriane Oliver 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"15",
                discarded=False,
            )
        )
    # Miss Marple 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"8",
                discarded=False,
            )
        )
    # Parker Pyne 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"10",
                discarded=False,
            )
        )
    # Tommy Beresford 2
    for i in range(2):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"12",
                discarded=False,
            )
        )
    # Lady Eileen "Bundle" Brent 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"11",
                discarded=False,
            )
        )
    # Tuppence Beresford 2
    for i in range(2):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"13",
                discarded=False,
            )
        )
    # Hercule Poirot 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"7",
                discarded=False,
            )
        )
    # Mr Satterthwaite 2
    for i in range(2):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="detective",
                description=f"9",
                discarded=False,
            )
        )

    # 22 eventos
    # Delay the murderer's espace! 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"23",
                discarded=False,
            )
        )
    # Point your suspicions 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"25",
                discarded=False,
            )
        )
    # Dead card folly 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"19",
                discarded=False,
            )
        )
    # Another Victim 2
    for i in range(2):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"18",
                discarded=False,
            )
        )
    # Look into the ashes 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"20",
                discarded=False,
            )
        )
    # Card trade 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"21",
                discarded=False,
            )
        )
    # And then there was one more... 2
    for i in range(2):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"22",
                discarded=False,
            )
        )
    # Early train to paddington 2
    for i in range(2):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="event",
                description=f"24",
                discarded=False,
            )
        )
    # Cards off the table 1
    cards.append(
        Card(
            game_id=game_id,
            player_id=None,
            card_type="event",
            description=f"17",
            discarded=False,
        )
    )

    # 4 devious
    # Social Faux Pas 3
    for i in range(3):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="devious",
                description=f"27",
                discarded=False,
            )
        )
    # Blackmailed 1
    cards.append(
        Card(
            game_id=game_id,
            player_id=None,
            card_type="devious",
            description=f"26",
            discarded=False,
        )
    )

    # 10 not so fast
    for i in range(10):
        cards.append(
            Card(
                game_id=game_id,
                player_id=None,
                card_type="not_so_fast",
                description="16",
                discarded=False,
            )
        )

    # 1 murderer escapes
    cards.append(
        Card(
            game_id=game_id,
            player_id=None,
            card_type="murderer_escapes",
            description="2",
            discarded=False,
        )
    )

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
            detail=f"Error al repartir cartas: {str(e)}",
        )

def get_turn_order(game_id: int, db) -> list[int]:
    """Devuelve la lista de player_id en el orden de turnos para una partida"""
    turn_rows = (
        db.query(Turn)
        .filter(Turn.game_id == game_id)
        .order_by(Turn.turn_number.asc())
        .all()
    )
    return [row.player_id for row in turn_rows]

async def process_card_selection_logic(select_data: Dict, db) -> Dict:
    """
    Función genérica para procesar selección de cartas
    """
    try:
        player_id = select_data["player_id"]
        game_id = select_data["game_id"]
        event_card_id = select_data.get("event_card_id")
        selected_card_id = select_data["selected_card_id"]
        event_name = select_data.get("event_name", "card_selection")
        available_cards_data = select_data.get("available_cards", [])
        to_player_id = select_data.get("to_player_id")
        
        # Selección de carta desde la mano para eventos de intercambio
        if event_name in ("card_trade", "dead_card_folly"):
            card_selection_service = CardSelectionService(db)
            return await card_selection_service.select_card_for_trade_or_folly(
                game_id=game_id,
                player_id=player_id,
                selected_card_id=selected_card_id,
                event_name=event_name,
                event_card_id=event_card_id,
                to_player_id=to_player_id,
            )

        # Los available_cards ya vienen como diccionarios del frontend
        # Convertirlos a objetos CardBase para el servicio
        available_cards = [
            CardBase(**card_data) if isinstance(card_data, dict) else card_data
            for card_data in available_cards_data
        ]

        # Validar que la carta seleccionada esté en las disponibles
        if event_card_id is not None:
            card = (
                db.query(Card)
                .filter(
                    Card.card_id == event_card_id,
                    Card.game_id == game_id,
                    Card.discarded.is_(False),
                )
                .first()
            )
            if not card:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Carta seleccionada no encontrada",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Falta event_card_id"
            )

        card.discarded = True
        card.player_id = None

        # Registrar descarte en Deck
        max_pos = (
            db.query(Deck.position_discard)
            .filter(Deck.game_id == game_id)
            .order_by(Deck.position_discard.desc())
            .first()
        )
        next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

        deck_row = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == card.card_id)
            .first()
        )

        if deck_row:
            deck_row.position_regular = None
            deck_row.position_draft = None
            deck_row.draft = False
            deck_row.taken = False
            deck_row.discarded = True
            deck_row.position_discard = next_pos
        else:
            db.add(
                Deck(
                    game_id=game_id,
                    card_id=card.card_id,
                    position_discard=next_pos,
                    discarded=True,
                )
            )
        next_pos += 1

        db.commit()

        card_selection_service = CardSelectionService(db)
        return await card_selection_service.select_card_from_available(
            game_id=game_id,
            player_id=player_id,
            selected_card_id=selected_card_id,
            available_cards=available_cards,
            event_name=event_name,
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al seleccionar carta: {str(e)}",
        )

async def choose_player_event_logic(choose_data: Dict, db) -> Dict:
    """
    Completa la acción de un evento que requiere elegir jugador.
    Despacha en base a event_name.
    """
    try:
        player_id = int(choose_data["player_id"])  # actor
        game_id = int(choose_data["game_id"])
        target_player_id = int(choose_data["target_player_id"])
        event_card_id = choose_data.get("event_card_id")
        secret_id = choose_data.get(
            "secret_id"
        )  # Solo para And Then There Was One More

        # Validar que el juego y el jugador objetivo existen en esa partida
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        event_name = game.event_active
        target_player = (
            db.query(Player)
            .filter(Player.player_id == target_player_id, Player.game_id == game_id)
            .first()
        )
        if not target_player:
            raise HTTPException(
                status_code=404, detail="Jugador objetivo no encontrado"
            )

        #  si no vino el event_card_id buscar carta de evento 17 en mano del actor
        if event_card_id is None and event_name == "Cards off the table":
            ev = (
                db.query(Card)
                .filter(
                    Card.game_id == game_id,
                    Card.player_id == player_id,
                    Card.discarded.is_(False),
                    Card.card_type == "event",
                    Card.description == "17",
                )
                .first()
            )
            if ev:
                event_card_id = ev.card_id
        elif event_name == "and_then_there_was_one_more_choose_player":
            # Buscar carta And Then There Was One More en mano
            ev = (
                db.query(Card)
                .filter(
                    Card.game_id == game_id,
                    Card.player_id == player_id,
                    Card.discarded.is_(False),
                    Card.card_type == "event",
                    Card.description == "22",
                )
                .first()
            )
            if ev:
                event_card_id = ev.card_id
        elif event_name == "card_trade":
            # Buscar carta Card Trade en mano
            ev = (
                db.query(Card)
                .filter(
                    Card.game_id == game_id,
                    Card.player_id == player_id,
                    Card.discarded.is_(False),
                    Card.card_type == "event",
                    Card.description == "21",
                )
                .first()
            )
            if ev:
                event_card_id = ev.card_id


        if event_name == "Cards off the table":
            result = await _apply_cards_off_the_table(
                player_id, game_id, target_player_id, event_card_id, db
            )
        elif event_name == "and_then_there_was_one_more_choose_player":
            if not secret_id:
                raise HTTPException(
                    status_code=400, detail="Falta secret_id para completar el evento"
                )
            result = await _apply_and_then_there_was_one_more(
                player_id, game_id, secret_id, target_player_id, event_card_id, db
            )
        elif event_name in ("card_trade", "card_trade_choose_player"):
            # Preparar selección de cartas para ambos jugadores
            card_selection_service = CardSelectionService(db)
            await card_selection_service.prepare_hand_selection_for_trade(
                game_id=game_id,
                actor_id=player_id,
                target_id=target_player_id,
                event_card_id=event_card_id or 0
            )
            result = {
                "message": "Jugador objetivo seleccionado. Ambos deben elegir carta para enviar",
                "event_executed": game.event_active,
                "game_id": game_id,
                "player_id": player_id,
                "additional_data": {
                    "target_player_id": target_player_id,
                    "event_card_id": event_card_id
                }
            }
        elif event_name == "point_your_suspicions":
            # Registrar voto
            state = POINT_VOTE_STATE.get(game_id)
            if not state:
                raise HTTPException(status_code=400, detail="No hay votación activa")
            # No permitir cambiar voto
            if player_id in state["votes"]:
                raise HTTPException(status_code=400, detail="El jugador ya votó")

            state["votes"][player_id] = target_player_id

            # Recalcular conteos y avisar por WS el estado de la votación
            counts: Dict[int, int] = {}
            for tgt in state["votes"].values():
                counts[tgt] = counts.get(tgt, 0) + 1

            await manager.broadcast(
                {
                    "titulo": "pys_voto_actualizado",
                    "datos": {
                        "game_id": game_id,
                        "voter_id": player_id,
                        "target_player_id": target_player_id,
                        "counts": counts,
                        "total_votes": len(state["votes"]),
                    },
                },
                str(game_id),
            )

            # ¿Terminaron de votar todos?
            total_players = db.query(Player).filter(Player.game_id == game_id).count()
            if len(state["votes"]) < total_players:
                return {
                    "event_executed": "pys_vote_registered",
                    "game_id": game_id,
                    "player_id": player_id,
                    "target_player_id": target_player_id,
                }

            # Finalizar: seleccionar ganador (empate => el elegido por el iniciador)
            if not counts:
                raise HTTPException(status_code=400, detail="Votación sin votos")

            max_votes = max(counts.values())
            candidates = [pid for pid, cnt in counts.items() if cnt == max_votes]

            winner_id = candidates[0]
            initiator_pick = state["votes"].get(state["initiator_id"])
            if initiator_pick in candidates:
                winner_id = initiator_pick

            # Pasar a etapa de elegir secreto del ganador
            game = db.query(Game).filter(Game.game_id == game_id).first()
            game.event_active = "point_your_suspicions_choose_secret"
            db.commit()

            secrets = (
                db.query(Secret)
                .filter(
                    Secret.game_id == game_id,
                    Secret.player_id == winner_id,
                    Secret.revealed.is_(False),
                )
                .all()
            )
            secrets_payload = [
                {
                    "secret_id": s.secret_id,
                    "description": s.description,
                    "player_id": s.player_id,
                    "revealed": s.revealed,
                }
                for s in secrets
            ]

            # Broadcast: resultados + pedir al ganador que elija secreto
            await manager.broadcast(
                {
                    "titulo": "pys_resultados",
                    "datos": {
                        "game_id": game_id,
                        "counts": counts,
                        "winner_player_id": winner_id,
                    },
                },
                str(game_id),
            )

            await manager.broadcast(
                {
                    "titulo": "elegir_secreto_evento",
                    "datos": {
                        "game_id": game_id,
                        "event_name": "point_your_suspicions_choose_secret",
                        "actor_player_id": winner_id,
                        "event_card_id": state["event_card_id"],
                        "secrets": secrets_payload,
                    },
                },
                str(game_id),
            )

            return {
                "event_executed": "pys_voting_finished",
                "game_id": game_id,
                "winner_player_id": winner_id,
                "counts": counts,
            }
        else:
            raise HTTPException(
                status_code=404, detail=f"Evento no soportado: {event_name}"
            )

        return result
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Error al completar la selección de jugador: {str(e)}",
        )
        
async def enviar_carta_logic(send_data: Dict, db) -> Dict:
    """
    Enviar una carta de un jugador a otro.
    - Si la carta es devious: no se agrega a la mano del receptor.
    - Si no es devious: se transfiere la carta y se actualizan manos.
    - Emite WS con estado actualizado.
    """
    try:
        game_id = int(send_data["game_id"])
        from_player_id = int(send_data["from_player_id"])
        to_player_id = int(send_data["to_player_id"])
        card_id = int(send_data["card_id"])
        event_card_id = send_data.get("event_card_id")

        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        if from_player_id == to_player_id:
            raise HTTPException(status_code=400, detail="No puedes enviarte una carta a ti mismo")

        # Validar carta en mano del emisor
        card = db.query(Card).filter(
            Card.card_id == card_id,
            Card.game_id == game_id,
            Card.player_id == from_player_id,
            Card.discarded.is_(False)
        ).first()
        if not card:
            raise HTTPException(status_code=404, detail="Carta no válida para enviar")

        is_devious = (card.card_type == "devious")

        # Mover carta
        card.player_id = to_player_id

        db.commit()

        # Descarta la carta de evento al final de la acción (solo para eventos de intercambio)
        # Se ejecuta una única vez: si ya se descartó, no hace nada.
        event_discarded = False
        if game.event_active in ("card_trade", "dead_card_folly"):
            event_desc = "21" if game.event_active == "card_trade" else "19"
            event_card = None
            # 1) si vino el id exacto, usarlo
            if event_card_id:
                event_card = db.query(Card).filter(
                    Card.game_id == game_id,
                    Card.card_id == int(event_card_id),
                    Card.discarded.is_(False)
                ).first()
            # 2) si no vino o no está disponible, buscar en la mano del emisor
            if not event_card:
                event_card = db.query(Card).filter(
                    Card.game_id == game_id,
                    Card.player_id == from_player_id,
                    Card.card_type == "event",
                    Card.description == event_desc,
                    Card.discarded.is_(False)
                ).first()

            if event_card:
                actor_id = event_card.player_id  # dueño antes del descarte
                await _discard_event_card(game_id, event_card.card_id, db)
                # Mano restante del actor tras descartar el evento
                actor_hand_cards = db.query(Card).filter(
                    Card.game_id == game_id,
                    Card.player_id == actor_id,
                    Card.discarded.is_(False),
                ).all()
                actor_remaining_hand = [
                    {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
                    for c in actor_hand_cards
                ]
                # Cartas descartadas (para payload consistente con otros eventos)
                discarded_cards = (
                    db.query(Card)
                    .join(Deck, Card.card_id == Deck.card_id)
                    .filter(
                        Deck.game_id == game_id,
                        Deck.discarded == True,
                        Deck.position_discard.isnot(None),
                    )
                    .order_by(Deck.position_discard.asc())
                    .all()
                )
                discarded_cards_serializable = [
                    {
                        "card_id": dc.card_id,
                        "game_id": dc.game_id,
                        "card_type": dc.card_type,
                        "description": dc.description,
                    }
                    for dc in discarded_cards
                ]

                # Cerrar el evento activo
                game.event_active = None
                db.commit()

                # WS: jugador_descarta (actor descarta la carta de evento)
                await manager.broadcast(
                    {
                        "titulo": "jugador_descarta",
                        "datos": {
                            "player_id": actor_id,
                            "game_id": game_id,
                            "discarded_cards": discarded_cards_serializable,
                            "remaining_hand": actor_remaining_hand,
                        },
                    },
                    str(game_id),
                )

                event_discarded = True
                
        # Preparar manos actualizadas
        from_hand = db.query(Card).filter(
            Card.game_id == game_id,
            Card.player_id == from_player_id,
            Card.discarded.is_(False),
        ).all()
        to_hand = db.query(Card).filter(
            Card.game_id == game_id,
            Card.player_id == to_player_id,
            Card.discarded.is_(False),
        ).all()

        from_hand_payload = [{"card_id": c.card_id, "card_type": c.card_type, "description": c.description} for c in from_hand]
        to_hand_payload = [{"card_id": c.card_id, "card_type": c.card_type, "description": c.description} for c in to_hand]
        to_player = db.query(Player).filter(Player.player_id == to_player_id).first()
        from_player = db.query(Player).filter(Player.player_id == from_player_id).first()
    
        # Broadcast del envío
        titulo = "carta_devious_enviada" if is_devious else "carta_enviada"
        if titulo == "carta_devious_enviada":
            await manager.broadcast({
                "titulo": titulo,
                "datos": {
                    "game_id": game_id,
                    "from_player_id": from_player_id,
                    "from_player_name": from_player.name,
                    "to_player_id": to_player_id,
                    "to_player_name": to_player.name,
                    "card_id": card_id,
                    "is_devious": is_devious,
                    "to_player_hand": to_hand_payload
                }
            }, str(game_id))

            if card.description == "26":
                return await play_devious_blackmailed(from_player_id, to_player_id, game_id, card_id, db)
            elif card.description == "27":
                return await play_devious_social_faux_pas(to_player_id, game_id, card_id, db)
            
        else:
            await manager.broadcast({
                "titulo": titulo,
                "datos": {
                    "game_id": game_id,
                    "from_player_id": from_player_id,
                    "to_player_id": to_player_id,
                    "card_id": card_id,
                    "is_devious": is_devious,
                    "from_player_hand": from_hand_payload,
                    "to_player_hand": to_hand_payload
                }
            }, str(game_id))

        return {
            "game_id": game_id,
            "from_player_id": from_player_id,
            "to_player_id": to_player_id,
            "card_id": card_id,
            "is_devious": is_devious,
            "from_player_hand": from_hand_payload,
            "to_player_hand": to_hand_payload,
            "event_discarded": event_discarded
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al enviar carta: {str(e)}")

async def _discard_event_card(game_id: int, card_id: int, db) -> None:
    """Descarta una carta de evento y la registra en Deck"""
    max_pos = (
        db.query(Deck.position_discard)
        .filter(Deck.game_id == game_id)
        .order_by(Deck.position_discard.desc())
        .first()
    )

    next_pos = max_pos[0] + 1 if max_pos and max_pos[0] is not None else 1

    ev = (
        db.query(Card)
        .filter(
            Card.card_id == card_id,
            Card.game_id == game_id,
            Card.discarded.is_(False),
        )
        .first()
    )
    # Si no se encuentra por id, intentar por tipo/desc aún en mano del actor
    if not ev:
        ev = (
            db.query(Card)
            .filter(
                Card.game_id == game_id,
                Card.discarded.is_(False),
                Card.card_type == "event",
                Card.description == "18",
            )
            .first()
        )
    if ev:
        ev.discarded = True
        ev.player_id = None
        deck_row = (
            db.query(Deck)
            .filter(Deck.game_id == game_id, Deck.card_id == ev.card_id)
            .order_by(Deck.discarded.asc(), Deck.taken.desc(), Deck.deck_id.asc())
            .first()
        )
        if deck_row:
            deck_row.position_regular = None
            deck_row.position_draft = None
            deck_row.draft = False
            deck_row.taken = False
            deck_row.discarded = True
            deck_row.position_discard = next_pos
        else:
            db.add(
                Deck(
                    game_id=game_id,
                    card_id=ev.card_id,
                    position_regular=None,
                    position_discard=next_pos,
                    discarded=True,
                    taken=False,
                    draft=False,
                )
            )
        next_pos += 1
    db.commit()

async def robar_draft_logic(draw_data: Dict, db) -> Dict:
    """
    Roba una carta del mazo draft, la agrega a la mano del jugador,
    y la reemplaza con la siguiente carta disponible del mazo regular.
    Retorna las 3 cartas draft actualizadas y emite broadcast.
    """
    try:
        game_id = draw_data["game_id"]
        player_id = draw_data["player_id"]
        card_id = draw_data["card_id"]

        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            await manager.broadcast(
                {
                    "titulo": "mensaje_error",
                    "datos": {
                        "status_code": 404,
                        "detail": "Partida no encontrada",
                        "game_id": game_id,
                    },
                }
            )
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        if game.state != "in_progress" or game.turn_player_id != player_id:
            await manager.broadcast(
                {
                    "titulo": "mensaje_error",
                    "datos": {
                        "status_code": 400,
                        "detail": "No es tu turno",
                        "game_id": game_id,
                    },
                },
                str(game_id),
            )
            raise HTTPException(status_code=400, detail="No es tu turno")

        game_service = GameService(db)
        player_service = PlayerService(db)

        # 2) Validar que la mano del jugador no esté completa (máximo 3 cartas)
        current_hand = (
            db.query(Card)
            .filter(
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded.is_(False),
            )
            .all()
        )
        if len(current_hand) >= 6:
            raise HTTPException(
                status_code=400, detail="La mano del jugador está completa"
            )

        # 3) Validar que la carta seleccionada está en el draft
        draft_card = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Card.card_id == card_id,
                Card.game_id == game_id,
                Card.player_id.is_(None),
                Card.discarded.is_(False),
                Deck.draft.is_(True),
            )
            .first()
        )

        if not draft_card:
            raise HTTPException(
                status_code=404, detail="Carta no encontrada en el draft"
            )

        # 4) Asignar la carta draft al jugador
        draft_card.player_id = player_id

        # 5) Actualizar Deck: quitar del draft
        deck_row = (
            db.query(Deck)
            .filter(Deck.card_id == card_id, Deck.game_id == game_id)
            .first()
        )

        if not deck_row:
            raise HTTPException(status_code=404, detail="Fila de Deck no encontrada")

        # Guardar la posición del draft que se va a liberar
        position_draft_to_fill = deck_row.position_draft

        # Actualizar Deck: quitar del draft
        deck_row.draft = False
        deck_row.taken = True
        deck_row.position_draft = None

        db.flush()

        # 6) Obtener la siguiente carta del mazo regular para reemplazar en draft
        next_regular = (
            db.query(Deck)
            .filter(
                Deck.game_id == game_id,
                Deck.position_regular.isnot(None),
                Deck.discarded.is_(False),
                Deck.taken.is_(False),
                Deck.draft.is_(False),
            )
            .order_by(Deck.position_regular.asc())
            .first()
        )

        # Cartas restantes en mazo (Deck no descartado)
        remaining = game_service.remaining_cards(game_id)

        if remaining <= 1:
            game = db.query(Game).filter(Game.game_id == game_id).first()
            if game:
                game.state = "finished"
                db.commit()

                murderer_player = (
                    db.query(Player)
                    .filter(Player.game_id == game_id, Player.murderer.is_(True))
                    .first()
                )
                accomplice_player = (
                    db.query(Player)
                    .filter(Player.game_id == game_id, Player.accomplice.is_(True))
                    .first()
                )

                end_payload = {
                    "titulo": "partida_termino",
                    "datos": {
                        "game_id": game_id,
                        "state": game.state,
                        "winner_murderer": murderer_player.player_id
                        if murderer_player
                        else None,
                        "winner_accomplice": accomplice_player.player_id
                        if accomplice_player
                        else None,
                    },
                }
                await manager.broadcast(jsonable_encoder(end_payload), str(game_id))

                return {
                    "game_id": game_id,
                    "state": game.state,
                    "winner_murderer": murderer_player and murderer_player.player_id,
                    "winner_accomplice": accomplice_player
                    and accomplice_player.player_id,
                }

        if next_regular:
            # Mover al draft
            next_regular.draft = True
            next_regular.position_draft = position_draft_to_fill
            next_regular.position_regular = None

        db.commit()

        # 7) Obtener las 3 cartas draft actualizadas
        draft_cards = (
            db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id, Deck.draft.is_(True), Card.discarded.is_(False)
            )
            .all()
        )

        draft_cards_serializable = [
            {
                "card_id": c.card_id,
                "game_id": c.game_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in draft_cards
        ]

        # 8) Obtener mano actualizada del jugador
        updated_hand = (
            db.query(Card)
            .filter(
                Card.player_id == player_id,
                Card.game_id == game_id,
                Card.discarded.is_(False),
            )
            .all()
        )

        player_hand_serializable = [
            {
                "card_id": c.card_id,
                "game_id": c.game_id,
                "card_type": c.card_type,
                "description": c.description,
            }
            for c in updated_hand
        ]

        # 9) Broadcast: notificar al jugador su mano actualizada
        await manager.broadcast(
            {
                "titulo": "jugador_repone",
                "datos": {
                    "game_id": game_id,
                    "player_id": player_id,
                    "new_player_hand": player_hand_serializable,
                },
            },
            str(game_id),
        )

        # 10) Broadcast: notificar a todos los jugadores el draft actualizado
        await manager.broadcast(
            {
                "titulo": "robar_draft",
                "datos": {"game_id": game_id, "draft_cards": draft_cards_serializable},
            },
            str(game_id),
        )

        return {
            "player_id": player_id,
            "game_id": game_id,
            "draft_cards": draft_cards_serializable,
            "player_hand": player_hand_serializable,
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al robar del draft: {str(e)}"
        )

async def robar_secreto_event_logic(choose_data: Dict, db) -> Dict:
    """Completa la acción de And Then There Was One More eligiendo secreto"""
    try:
        player_id = choose_data["player_id"]
        game_id = choose_data["game_id"]
        secret_id = choose_data["secret_id"]
        event_card_id = choose_data.get("event_card_id")

        # Validar que la partida existe
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        event_name = game.event_active
        
        # Devious: Blackmailed -> mostrar en privado al from_player_id (sin revelar)
        if event_name == "blackmailed_choose_secret":
            state = BLACKMAILED_STATE.get(game_id)
            if not state:
                raise HTTPException(status_code=400, detail="Estado de Blackmailed no encontrado")

            from_player_id = state.get("from_player_id")
            to_player_expected = state.get("to_player_id")
            if to_player_expected != player_id:
                raise HTTPException(status_code=400, detail="Solo el jugador objetivo puede elegir el secreto")

            # Validar que el secreto sea del jugador objetivo (no importa si está revelado, pero mejor no revelado)
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.player_id == player_id,
                )
                .first()
            )
            if not secret:
                raise HTTPException(status_code=404, detail="Secreto no válido para este jugador")

            # NO cambiar revealed ni reasignar; solo mostrar en privado
            secret_data = {
                "secret_id": secret.secret_id,
                "description": secret.description,
                "player_id": secret.player_id,
                "revealed": bool(secret.revealed),
            }

            # Enviar a toda la sala pero con actor_player_id = from_player_id
            # El front debe mostrarlo solo al actor indicado.
            await manager.broadcast(
                {
                    "titulo": "mostrar_secreto",
                    "datos": {
                        "game_id": game_id,
                        "actor_player_id": from_player_id,
                        "target_player_id": player_id,
                        "secret": secret_data,
                    },
                },
                str(game_id),
            )

            # Cerrar evento y limpiar estado
            game.event_active = None
            db.commit()
            try:
                BLACKMAILED_STATE.pop(game_id, None)
            except Exception:
                pass

            return {
                "message": "Secreto mostrado en privado por Blackmailed",
                "event_executed": "blackmailed_peek",
                "game_id": game_id,
                "player_id": player_id,
                "seen_by": from_player_id,
                "secret_id": secret_id,
            }

        
        # Nuevo flujo: devious social faux pas (objetivo revela uno de sus secretos no revelados)
        if event_name == "social_faux_pas_choose_secret":
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.player_id == player_id,
                    Secret.revealed.is_(False),
                )
                .first()
            )
            if not secret:
                raise HTTPException(
                    status_code=404,
                    detail="Secreto no válido para revelar (ya revelado o no pertenece al jugador)",
                )

            secret.revealed = True
            db.commit()

            # Revelar asesino si corresponde
            if secret.description == "3":
                await revelar_asesino_logic(db, game_id, manager)

            await manager.broadcast(
                {
                    "titulo": "revelar_secreto",
                    "datos": {
                        "message": "Secreto revelado por efecto de carta devious",
                        "game_id": game_id,
                        "secret_id": secret.secret_id,
                        "target_player_id": secret.player_id,
                        "secreto_revelado": secret.revealed,
                        "event_name": event_name,
                    },
                },
                str(game_id),
            )

            # Actualizar desgracia social
            await _broadcast_social_disgrace(db, game_id, [secret.player_id])

            # Limpiar evento activo
            game.event_active = None
            db.commit()

            return {
                "message": "Secreto revelado (social_faux_pas)",
                "event_executed": "social_faux_pas_reveal",
                "game_id": game_id,
                "player_id": player_id,
                "secret_id": secret_id,
            }

        if event_name == "point_your_suspicions_choose_secret":
            # El ganador debe revelar un secreto propio no revelado
            secret = (
                db.query(Secret)
                .filter(
                    Secret.secret_id == secret_id,
                    Secret.game_id == game_id,
                    Secret.player_id == player_id,
                    Secret.revealed == False,
                )
                .first()
            )
            if not secret:
                raise HTTPException(
                    status_code=404,
                    detail="Secreto no válido para revelar en Point Your Suspicions",
                )

            # Revelar y opcionalmente anunciar asesino
            secret.revealed = True
            db.flush()
            if secret.description == "3":
                await revelar_asesino_logic(db, game_id, manager)

            # Tomar datos del estado de votación
            state = POINT_VOTE_STATE.get(game_id, {})
            initiator_id = state.get("initiator_id")
            ev_id = state.get("event_card_id") or event_card_id

            # Descartar la carta 25 del iniciador
            if ev_id:
                try:
                    await _discard_event_card(game_id, ev_id, db)
                except Exception:
                    pass

            # Estado del descarte (global)
            discarded_cards = (
                db.query(Card)
                .join(Deck, Card.card_id == Deck.card_id)
                .filter(
                    Deck.game_id == game_id,
                    Deck.discarded == True,
                    Deck.position_discard.isnot(None),
                )
                .order_by(Deck.position_discard.asc())
                .all()
            )
            discarded_cards_serializable = [
                {
                    "card_id": card.card_id,
                    "game_id": card.game_id,
                    "card_type": card.card_type,
                    "description": card.description,
                }
                for card in discarded_cards
            ]

            # Broadcast: revelar secreto del ganador
            await manager.broadcast(
                {
                    "titulo": "revelar_secreto",
                    "datos": {
                        "message": "Secreto revelado por votación",
                        "game_id": game_id,
                        "target_player_id": secret.player_id,
                        "secret_id": secret.secret_id,
                        "secreto_revelado": secret.revealed,
                    },
                },
                str(game_id),
            )

            # Actualizar desgracia social del ganador
            await _broadcast_social_disgrace(db, game_id, [secret.player_id])

            # Cerrar evento
            game.event_active = None
            db.commit()

            # Broadcast final: el iniciador descarta la carta 25 (jugador_descarta)
            if initiator_id is not None:
                initiator_hand_cards = (
                    db.query(Card)
                    .filter(
                        Card.game_id == game_id,
                        Card.player_id == initiator_id,
                        Card.discarded.is_(False),
                    )
                    .all()
                )
                initiator_remaining_hand = [
                    {"card_id": c.card_id, "card_type": c.card_type, "description": c.description}
                    for c in initiator_hand_cards
                ]
                await manager.broadcast(
                    {
                        "titulo": "jugador_descarta",
                        "datos": {
                            "player_id": initiator_id,
                            "game_id": game_id,
                            "discarded_cards": discarded_cards_serializable,
                            "remaining_hand": initiator_remaining_hand,
                        },
                    },
                    str(game_id),
                )

            # Limpiar estado de la votación
            if game_id in POINT_VOTE_STATE:
                POINT_VOTE_STATE.pop(game_id, None)

            return {
                "message": "Point Your Suspicions completado",
                "event_executed": "point_your_suspicions_reveal",
                "game_id": game_id,
                "player_id": player_id,
                "secret_id": secret_id,
            }

        # Flujo para And Then There Was One More
        # Validar que el secreto existe y está revelado
        query = db.query(Secret).filter(
            Secret.secret_id == secret_id,
            Secret.game_id == game_id,
            Secret.revealed == True,
            Secret.description.notin_(["3", "4"]),
        )
        secret = query.first()

        if not secret:
            raise HTTPException(
                status_code=404, detail="Secreto no encontrado o no está revelado"
            )

        # Obtener jugador original del secreto
        original_player_id = secret.player_id

        # Obtener todos los jugadores excepto el original para reassignar
        players = (
            db.query(Player)
            .filter(Player.game_id == game_id, Player.player_id != original_player_id)
            .all()
        )

        players_payload = [{"player_id": p.player_id, "name": p.name} for p in players]

        # Marcar evento activo para siguiente paso
        game.event_active = "and_then_there_was_one_more_choose_player"
        db.commit()

        # Enviar WebSocket para elegir jugador objetivo
        await manager.broadcast(
            {
                "titulo": "elegir_jugador_evento",
                "datos": {
                    "game_id": game_id,
                    "event_name": game.event_active,
                    "actor_player_id": player_id,
                    "event_card_id": event_card_id,
                    "secret_id": secret_id,
                    "players": players_payload,
                },
            },
            str(game_id),
        )

        return {
            "message": "Secreto seleccionado, ahora elige un jugador objetivo",
            "event_executed": "and_then_there_was_one_more_choose_player",
            "game_id": game_id,
            "player_id": player_id,
            "secret_id": secret_id,
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Error al elegir secreto: {str(e)}"
        )

async def revelar_asesino_logic(db: Session, game_id: int, manager: Any):
    """
    Busca al asesino (secreto "3") y al cómplice (secreto "4")
    y emite un broadcast con su información.
    """

    murderer_player = (
        db.query(Player)
        .join(Player.secrets)
        .filter(
            Secret.description == "3",
            Secret.game_id == game_id,
            Player.game_id == game_id,
        )
        .first()
    )

    accomplice_player = (
        db.query(Player)
        .join(Player.secrets)
        .filter(
            Secret.description == "4",
            Secret.game_id == game_id,
            Player.game_id == game_id,
        )
        .first()
    )

    asesino_data = None
    if murderer_player:
        asesino_data = {
            "player_id": murderer_player.player_id,
            "name": murderer_player.name,
            "avatar": murderer_player.avatar,
        }
    else:
        print(
            f"Info: No se encontró Asesino (secreto '3') para el juego {game_id} en esta revelación."
        )

    complice_data = None
    if accomplice_player:
        complice_data = {
            "player_id": accomplice_player.player_id,
            "name": accomplice_player.name,
            "avatar": accomplice_player.avatar,
        }

    if not asesino_data and not complice_data:
        print(
            f"Error de lógica: No se encontró ni asesino ni cómplice para revelar en el juego {game_id}."
        )
        return

    await manager.broadcast(
        {
            "titulo": "revelar_asesino",
            "datos": {
                "message": "El jugador objetivo reveló el asesino",
                "game_id": game_id,
                "asesino": asesino_data,
                "complice": complice_data,
            },
        },
        str(game_id),
    )

def _compute_social_disgrace(db, game_id: int, player_id: int) -> bool:
    """
    Devuelve True si:
    - El jugador tiene revelado el secreto de 'complice' (description == "4"), o
    - Tiene todos sus secretos revelados.
    Si no tiene secretos, devuelve False.
    """
    secrets = (
        db.query(Secret)
        .filter(Secret.game_id == game_id, Secret.player_id == player_id)
        .all()
    )
    if not secrets:
        return False
    
    if any(getattr(s, "description", None) == "4" and bool(getattr(s, "revealed", False)) for s in secrets):
        return True

    return all(bool(s.revealed) for s in secrets)

async def finish_by_social_disgrace(db, game_id: int) -> None:
    """
    Si todos los inocentes (no asesino ni cómplice) están en desgracia social,
    marca la partida como finalizada y emite 'partida_termino' con razón 'desgracia_social'.
    """
    try:
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game or game.state == "finished":
            return
        """"
        murderer = db.query(Player).filter(
            Player.game_id == game_id, Player.murderer.is_(True)
        ).first()
        accomplice = db.query(Player).filter(
            Player.game_id == game_id, Player.accomplice.is_(True)
        ).first()
        """
        players = db.query(Player).filter(Player.game_id == game_id).all()
        innocents = [p for p in players if not p.murderer and not p.accomplice]
        if not innocents:
            return

        if all(bool(p.social_disgrace) for p in innocents):
            game.state = "finished"
            db.commit()
        
            murderer_player = (
                db.query(Player)
                .join(Player.secrets)
                .filter(
                    Secret.description == "3",
                    Secret.game_id == game_id,
                    Player.game_id == game_id,
                )
                .first()
            )

            accomplice_player = (
                db.query(Player)
                .join(Player.secrets)
                .filter(
                    Secret.description == "4",
                    Secret.game_id == game_id,
                    Player.game_id == game_id,
                )
                .first()
            )

            asesino_data = None
            if murderer_player:
                asesino_data = {
                    "player_id": murderer_player.player_id,
                    "name": murderer_player.name,
                    "avatar": murderer_player.avatar,
                }
            else:
                print(
                    f"Info: No se encontró Asesino (secreto '3') para el juego {game_id} en esta revelación."
                )

            complice_data = None
            if accomplice_player:
                complice_data = {
                    "player_id": accomplice_player.player_id,
                    "name": accomplice_player.name,
                    "avatar": accomplice_player.avatar,
                }

            if not asesino_data and not complice_data:
                print(
                    f"Error de lógica: No se encontró ni asesino ni cómplice para revelar en el juego {game_id}."
                )
                return

            end_payload = {
                "titulo": "victoria_desgracia_social",
                "datos": {
                    "message": "",
                    "game_id": game_id,
                    "asesino": asesino_data,
                    "complice": complice_data,
                },
            }
            await manager.broadcast(jsonable_encoder(end_payload), str(game_id))
    except Exception:
        # No romper el flujo si algo falla aquí
        pass

async def _broadcast_social_disgrace(db, game_id: int, player_ids: List[int]) -> None:
    """
    Recalcula, persiste en Player.social_disgrace y emite WS con el estado actualizado.
    """
    unique_ids = list({int(pid) for pid in player_ids if pid is not None})
    if not unique_ids:
        return

    updates = []
    for pid in unique_ids:
        value = _compute_social_disgrace(db, game_id, pid)
        player = (
            db.query(Player)
            .filter(Player.game_id == game_id, Player.player_id == pid)
            .first()
        )
        if player:
            player.social_disgrace = value  # persistir valor
        updates.append({"player_id": pid, "desgracia_social": value})

    # No hacemos commit fuerte aquí para no romper transacciones; un flush es suficiente
    try:
        db.flush()
        db.commit()
    except Exception:
        pass

    await manager.broadcast(
        {
            "titulo": "desgracia_social_actualizada",
            "datos": {"game_id": game_id, "players_social_disgrace": updates},
        },
        str(game_id),
    )

    await finish_by_social_disgrace(db, game_id)

async def _start_turn_timer(game_id: int, db) -> None:
    """
    Arranca SIEMPRE un temporizador nuevo:
    - Cancela el anterior si existía.
    - Incrementa el epoch y lo pasa al runner.
    """
    # Cancelar el anterior si existía
    prev = TURN_TIMERS.get(game_id, {}).get("task")
    if prev and not prev.done():
        try:
            prev.cancel()
        except Exception:
            pass

    epoch = TURN_EPOCH.get(game_id, 0) + 1
    TURN_EPOCH[game_id] = epoch

    # Crear y guardar task
    task = asyncio.create_task(_run_turn_timer(game_id, db, epoch))
    TURN_TIMERS[game_id] = {"task": task}

async def _run_turn_timer(game_id: int, db, epoch: int) -> None:
    """
    Temporizador de turno (delta-based):
    - Arranca con TURN_TIMER_SECONDS.
    - PAUSA inmediatamente si hay event_active y REANUDA con los segundos restantes al terminar.
    - Solo pasa de turno cuando remaining llega a 0 y NO hay evento activo.
    - Usa epoch + lock + lecturas frescas (SessionLocal) para evitar carreras y caché ORM.
    """
    from app.database import SessionLocal
    import asyncio

    def _get_state_cols():
        # Devuelve (turn_player_id, state, event_active) con sesión nueva 
        with SessionLocal() as s:
            row = (
                s.query(Game.turn_player_id, Game.state, Game.event_active)
                .filter(Game.game_id == game_id)
                .first()
            )
            return row

    try:
        row0 = _get_state_cols()
        if not row0:
            return
        turn_player_id, state0, ev0 = row0
        if state0 != "in_progress":
            return

        loop = asyncio.get_running_loop()
        # Estado del timer
        remaining = float(TURN_TIMER_SECONDS)
        paused = bool(ev0)
        last_tick = loop.time()
        last_reported = None

        # Primer broadcast
        await manager.broadcast(
            {
                "titulo": "timer_update",
                "datos": {
                    "game_id": game_id,
                    "current_turn_player_id": turn_player_id,
                    "remaining_seconds": int(remaining),
                    "event_active": ev0,
                    "waiting_event": bool(ev0),
                },
            },
            str(game_id),
        )

        while True:
            # Invalidación por epoch
            if TURN_EPOCH.get(game_id) != epoch:
                break

            row = _get_state_cols()
            if not row:
                break
            cur_turn, state, event_active = row
            if state != "in_progress":
                break
            if cur_turn != turn_player_id:
                # Cambió el turno (otro lado lo pasó)
                break

            now = loop.time()

            # Toggle pausa según event_active
            if event_active and not paused:
                paused = True
                # No consumir tiempo durante la pausa
                last_tick = now
            elif not event_active and paused:
                paused = False
                # Reanudar: reiniciar baseline para delta
                last_tick = now

            # Consumir tiempo solo si no está en pausa
            if not paused:
                delta = now - last_tick
                if delta > 0:
                    remaining = max(0.0, remaining - delta)
                    last_tick = now
            else:
                # En pausa, descartamos tiempo transcurrido
                last_tick = now

            rem_int = int(remaining)

            if rem_int != last_reported:
                last_reported = rem_int
                await manager.broadcast(
                    {
                        "titulo": "timer_update",
                        "datos": {
                            "game_id": game_id,
                            "current_turn_player_id": turn_player_id,
                            "remaining_seconds": rem_int,
                            "event_active": event_active,
                            "waiting_event": bool(event_active),
                        },
                    },
                    str(game_id),
                )

            # Llegó a 0 y no está en pausa: intentar pasar turno
            if not paused and rem_int <= 0:
                # Releer justo antes (evita carrera: si apareció evento, no pasar)
                row_now = _get_state_cols()
                if not row_now:
                    break
                cur_now, st_now, ev_now = row_now
                if st_now != "in_progress" or cur_now != turn_player_id:
                    break
                if ev_now:
                    # Evento apareció justo al expirar: pausar y continuar
                    paused = True
                    last_tick = loop.time()
                    await manager.broadcast(
                        {
                            "titulo": "timer_update",
                            "datos": {
                                "game_id": game_id,
                                "current_turn_player_id": turn_player_id,
                                "remaining_seconds": 0,
                                "event_active": ev_now,
                                "waiting_event": True,
                            },
                        },
                        str(game_id),
                    )
                    await asyncio.sleep(0.5)
                    continue

                # Pasar turno (serializado y revalidado)
                try:
                    async with _get_turn_lock(game_id):
                        if TURN_EPOCH.get(game_id) != epoch:
                            break
                        cur3, st3, ev3 = _get_state_cols()
                        if not cur3 or st3 != "in_progress" or cur3 != turn_player_id or ev3:
                            # Cambió algo o apareció evento: volver al loop
                            await asyncio.sleep(0.25)
                            continue

                        # Invalidar timers viejos y cancelar actual
                        TURN_EPOCH[game_id] = TURN_EPOCH.get(game_id, 0) + 1
                        prev = TURN_TIMERS.get(game_id, {}).get("task")
                        if prev and not prev.done():
                            try:
                                prev.cancel()
                            except Exception:
                                pass
                    # Llamar fuera del lock
                    await next_turn_logic(game_id, db, auto=True)
                except asyncio.CancelledError:
                    return
                except Exception:
                    pass
                break

            await asyncio.sleep(0.25)
    except asyncio.CancelledError:
        return
    finally:
        try:
            row = TURN_TIMERS.get(game_id)
            if row and row.get("task") and row["task"].done():
                TURN_TIMERS.pop(game_id, None)
        except Exception:
            pass
