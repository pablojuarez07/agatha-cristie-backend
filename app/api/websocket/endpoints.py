from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from collections import defaultdict

websocket_router = APIRouter()


class ConnectionManager:
    def __init__(self):
        # Lista de partidas = todos en la lista de partidas
        self.lobby_connections: list[WebSocket] = []

        # Partidas = diccionario {partida_id: [websockets]}
        self.partida_connections: dict[str, list[WebSocket]] = defaultdict(list)

    # Lista de partidas
    async def connect_lobby(self, websocket: WebSocket):
        await websocket.accept()
        self.lobby_connections.append(websocket)

    def disconnect_lobby(self, websocket: WebSocket):
        if websocket in self.lobby_connections:
            self.lobby_connections.remove(websocket)

    async def broadcast_lobby(self, message: str):
        """Enviar mensaje a todos los que están en el lobby"""
        for ws in self.lobby_connections:
            await ws.send_text(message)

    # Partida
    async def connect_partida(self, partida_id: str, websocket: WebSocket):
        await websocket.accept()
        self.partida_connections[partida_id].append(websocket)

    def disconnect_partida(self, partida_id: str, websocket: WebSocket):
        if websocket in self.partida_connections[partida_id]:
            self.partida_connections[partida_id].remove(websocket)
        # limpiar lista si quedó vacía
        if not self.partida_connections[partida_id]:
            del self.partida_connections[partida_id]

    async def broadcast_partida(self, partida_id: str, message: str):
        """Enviar mensaje solo a los jugadores de una partida"""
        for ws in self.partida_connections.get(partida_id, []):
            await ws.send_text(message)


manager = ConnectionManager()


# Endpoint WS Lista de partidas
@websocket_router.websocket("/ws/partidas")
async def ws_lobby(websocket: WebSocket):
    await manager.connect_lobby(websocket)
    try:
        while True:
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect_lobby(websocket)


# Endpoint WS Partida
@websocket_router.websocket("/ws/partida/{game_id}")
async def ws_partida(websocket: WebSocket, game_id: str):
    await manager.connect_partida(game_id, websocket)
    try:
        while True:
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect_partida(game_id, websocket)
