import pytest
import asyncio

# Mock WebSocket para testear
class FakeWebSocket:
    def __init__(self, name):
        self.name = name
        self.sent_messages = []
        self.closed = False

    async def send_text(self, message: str):
        if self.closed:
            raise RuntimeError(f"WebSocket {self.name} ya cerrado")
        self.sent_messages.append(message)

    async def close(self):
        self.closed = True


# ConnectionManager
class ConnectionManager:
    def __init__(self):
        self.connections: list[tuple[str | None, str, FakeWebSocket]] = []

    def connect(self, ws_id: str, websocket: FakeWebSocket):
        self.connections.append((None, ws_id, websocket))

    async def disconnect(self, websocket: FakeWebSocket):
        self.connections = [
            (g, w, ws) for (g, w, ws) in self.connections if ws != websocket
        ]
        try:
            await websocket.close()
        except Exception:
            pass

    async def broadcast(self, message: str, game_id: str | None = None):
        for g, w, ws in self.connections:
            if game_id is None or g == game_id:
                await ws.send_text(message)

    def set_game(self, ws_id: str, game_id: str | None):
        for i, (g, w, ws) in enumerate(self.connections):
            if w == ws_id:
                self.connections[i] = (game_id, ws_id, ws)
                break


# TESTS
@pytest.mark.asyncio
async def test_connect_and_broadcast():
    manager = ConnectionManager()
    ws1, ws2, ws3 = FakeWebSocket("ws1"), FakeWebSocket("ws2"), FakeWebSocket("ws3")

    # Conectar
    manager.connect("1", ws1)
    manager.connect("2", ws2)
    manager.connect("3", ws3)

    # Asignar partidas
    manager.set_game("2", "gameA")
    manager.set_game("3", "gameA")

    # Broadcast global
    await manager.broadcast("mensaje global")
    assert ws1.sent_messages == ["mensaje global"]
    assert ws2.sent_messages == ["mensaje global"]
    assert ws3.sent_messages == ["mensaje global"]

    # Broadcast solo a gameA
    await manager.broadcast("mensaje gameA", "gameA")
    assert ws1.sent_messages == ["mensaje global"]  # no recibe nada nuevo
    assert ws2.sent_messages == ["mensaje global", "mensaje gameA"]
    assert ws3.sent_messages == ["mensaje global", "mensaje gameA"]

@pytest.mark.asyncio
async def test_disconnect():
    manager = ConnectionManager()
    ws1, ws2 = FakeWebSocket("ws1"), FakeWebSocket("ws2")

    manager.connect("1", ws1)
    manager.connect("2", ws2)

    await manager.disconnect(ws2)

    assert ws2.closed is True
    assert all(ws != ws2 for (_, _, ws) in manager.connections)
