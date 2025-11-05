from typing import Any
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, Depends
#from collections import defaultdict
#from app.api.websocket.reconnect import reconnect_logic
#from app.api.rest.endpoints import db_dependency
import uuid
import json

class ConnectionManager:
    def __init__(self):
        # Cada conexión: (game_id, ws_id, websocket)
        self.connections: list[tuple[str | None, str, WebSocket]] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        ws_id = str(uuid.uuid4())
        game_id = None
        self.connections.append((game_id, ws_id, websocket))
        await websocket.send_json({"titulo": "websocket id", "datos": {"ws_id": ws_id}})
        return ws_id

    async def disconnect(self, websocket: WebSocket):
        self.connections = [
            (g, w, ws) for (g, w, ws) in self.connections if ws != websocket
        ]
        
        try:
            await websocket.close()
        except Exception:
            pass

    async def broadcast(self, message: dict | str, game_id: str | None = None):
        """
        Enviar mensaje:
        - Si game_id = None → a todos (ej. lobby)
        - Si game_id = X → solo a los que están en esa partida
        """
        if isinstance(message, dict):
            message = json.dumps(message)
        for g, w, ws in self.connections:
            if game_id is None or g == game_id:
                await ws.send_text(message)

    def set_game(self, ws_id: str, game_id: str | None):
        """Actualizar el game_id de una conexión"""
        for i, (g, w, ws) in enumerate(self.connections):
            if w == ws_id:
                self.connections[i] = (game_id, ws_id, ws)
                break
            
    async def send(self, message: Any, ws_id: str) -> None:
        """Envía un mensaje solo al websocket indicado por ws_id."""
        # Asumiendo que self.connections es una colección de tuplas (game_id_str, ws_id, websocket)
        for g, w, ws in list(self.connections):
            if w == ws_id:
                try:
                    await ws.send_json(message)
                except Exception:
                    pass
                return
        # Si no se encuentra, no explotamos.
        return


manager = ConnectionManager()