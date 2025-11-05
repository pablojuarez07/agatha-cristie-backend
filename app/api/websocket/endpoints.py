from typing import Annotated, Any
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, Depends
from requests import Session
#from collections import defaultdict
from app.api.websocket.reconnect import reconnect_logic
from app.api.websocket.manager import manager
#from app.api.rest.endpoints import db_dependency
from app.database import SessionLocal, engine, get_db
#import uuid
#import json

websocket_router = APIRouter()

db_dependency = Annotated[Session, Depends(get_db)]




# Endpoint WS
@websocket_router.websocket("/ws/partidas")
async def ws(websocket: WebSocket):
    ws_id = await manager.connect(websocket)
    db = SessionLocal() 
    try:
        while True:
            data = await websocket.receive_json()
            action = data.get("action")
            if action == "reconnect":
                # Esperamos { action: "reconnect", game_id, player_id }
                # Aceptar game_id/player_id o alias game/player
                game_id_raw = data.get("game_id", data.get("game"))
                player_id_raw = data.get("player_id", data.get("player"))
                if game_id_raw is None or player_id_raw is None:
                    await manager.send(
                        {"titulo": "reconnect_error", "datos": {"detail": "Faltan game_id y/o player_id"}},
                        ws_id,
                    )
                    continue
                try:
                    game_id = int(game_id_raw)
                    player_id = int(player_id_raw)
                except Exception:
                    await manager.send(
                        {"titulo": "reconnect_error", "datos": {"detail": "game_id/player_id inválidos"}},
                        ws_id,
                    )
                    continue
                try:
                    await reconnect_logic(player_id, game_id, ws_id, db)
                    # Opcional: ACK explícito
                    await manager.send(
                        {"titulo": "reconnect_ok", "datos": {"game_id": game_id, "player_id": player_id}},
                        ws_id,
                    )
                except HTTPException as e:
                    await manager.send(
                        {
                            "titulo": "reconnect_error",
                            "datos": {
                                "game_id": game_id,
                                "player_id": player_id,
                                "status_code": e.status_code,
                                "detail": e.detail,
                            },
                        },
                        ws_id,
                    )
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    finally:
        db.close()
