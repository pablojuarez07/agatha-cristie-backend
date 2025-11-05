from typing import Dict
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from app.api.websocket.manager import manager
from app.crud import get_game_started_logic, get_lobby_logic, get_player_hand_logic
from app.models import Game, Player, Secret, Sets, SetCards, Card

async def reconnect_logic(player_id: int, game_id: int, ws_id: str, db) -> Dict:
    """
    Reasigna la conexión WS del jugador a su partida y devuelve el estado actual para ese cliente.
    - Valida player_id y game_id.
    - Asocia ws_id al game_id y al player_id en el manager.
    - Envía por WS (solo al cliente reconectado) el estado actual.
    """
    try:
        game = db.query(Game).filter(Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")

        player = (
            db.query(Player)
            .filter(Player.player_id == player_id, Player.game_id == game_id)
            .first()
        )
        if not player:
            raise HTTPException(status_code=404, detail="Jugador no encontrado en la partida")

        # Asociar ws a la sala y al jugador
        manager.set_game(ws_id, str(game_id))

        # Estado actual de la partida
        if game.state == "waiting":
            state_payload = get_lobby_logic(game_id, db)
        else:
            state_payload = get_game_started_logic(game_id, db)

        # Mano del jugador (si aplica)
        try:
            hand_payload = get_player_hand_logic(player_id, game_id, db)
        except Exception:
            hand_payload = {"player_id": player_id, "hand": []}

        # Secretos del jugador (incluye revealed)
        secrets = (
            db.query(Secret)
            .filter(Secret.game_id == game_id, Secret.player_id == player_id)
            .all()
        )
        secrets_payload = [
            {
                "secret_id": s.secret_id,
                "description": s.description,
                "revealed": s.revealed,
                "player_id": s.player_id,
            }
            for s in secrets
        ]

        # Sets del jugador (complete/played) con cartas
        player_sets = (
            db.query(Sets)
            .filter(
                Sets.game_id == game_id,
                Sets.player_id == player_id,
                Sets.status.in_(["complete", "played"]),
            )
            .all()
        )
        sets_payload = []
        for s in player_sets:
            sc = db.query(SetCards).filter(SetCards.set_id == s.set_id).all()
            card_ids = [x.card_id for x in sc]
            cards = db.query(Card).filter(Card.card_id.in_(card_ids)).all()
            sets_payload.append(
                {
                    "set_id": s.set_id,
                    "detective_type": s.detective_type,
                    "status": s.status,
                    "cards": [
                        {"card_id": c.card_id, "description": c.description, "card_type": c.card_type}
                        for c in cards
                    ],
                }
            )

        # Info de jugador y partida pedida
        player_info = {
            "player_id": player.player_id,
            "name": player.name,
            "avatar": player.avatar,
            "murderer": player.murderer,
            "accomplice": player.accomplice,
            "social_disgrace": player.social_disgrace,
            "secrets": secrets_payload,
            "sets": sets_payload,
        }
        game_info = {
            "game_id": game.game_id,
            "state": game.state,
            "turn_player_id": game.turn_player_id,
            "event_active": game.event_active,
        }
        
        ws_payload = {
            "titulo": "reconnect_state",
            "datos": {
                "game": {
                    "id": game_info["game_id"],
                    "state": game_info["state"],
                    "turn_player_id": game_info["turn_player_id"],
                    "event_active": game_info["event_active"],
                    "snapshot": state_payload,  # lobby o partida
                },
                "player": {
                    "id": player_info["player_id"],
                    "name": player_info["name"],
                    "avatar": player_info["avatar"],
                    "murderer": player_info["murderer"],
                    "accomplice": player_info["accomplice"],
                    "social_disgrace": player_info["social_disgrace"],
                    "hand": hand_payload.get("hand", []),
                    "secrets": player_info["secrets"],
                    "sets": player_info["sets"],
                },
            },
        }

        # Enviar SOLO al ws_id reconectado
        if hasattr(manager, "send"):
            await manager.send(jsonable_encoder(ws_payload), ws_id)
        else:
            # Fallback: si no existe send(), al menos evitar romper
            await manager.broadcast(jsonable_encoder(ws_payload), str(game_id))

        return {
            "game_id": game_id,
            "player_id": player_id,
            "reconnected": True,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al reconectar: {str(e)}"
        )