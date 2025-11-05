import pytest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Game, Player, Secret, Sets, SetCards, Card
from app.api.websocket.manager import ConnectionManager
from app.api.websocket import reconnect as reconnect_mod


# --------- Dummies de WebSocket ---------
class FakeWebSocket:
    def __init__(self, name="ws"):
        self.name = name
        self.accepted = False
        self.closed = False
        self.sent_text = []
        self.sent_json = []

    async def accept(self):
        self.accepted = True

    async def send_text(self, message: str):
        if self.closed:
            raise RuntimeError("cerrado")
        self.sent_text.append(message)

    async def send_json(self, message):
        if self.closed:
            raise RuntimeError("cerrado")
        self.sent_json.append(message)

    async def close(self):
        self.closed = True


# --------- Helpers de base de datos para reconnect_logic ---------
@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=engine)
    try:
        session = TestingSessionLocal()
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def mk_game(game_id: int, turn_player_id: int, state="in_progress", event_active=None):
    return Game(
        game_id=game_id,
        state=state,
        max_players=6,
        min_players=2,
        host_id=turn_player_id,
        turn_player_id=turn_player_id,
        event_active=event_active,
    )


def mk_player(player_id: int, game_id: int, name="P"):
    return Player(
        player_id=player_id,
        game_id=game_id,
        name=name,
        birthday=date(1990, 1, 1),
        avatar="a.png",
        murderer=False,
        accomplice=True,
        social_disgrace=False,
    )


# ==================== Tests de ConnectionManager ====================

@pytest.mark.asyncio
async def test_manager_connect_setgame_broadcast_send_disconnect():
    m = ConnectionManager()
    ws1 = FakeWebSocket("ws1")
    ws2 = FakeWebSocket("ws2")

    # connect devuelve ws_id y envía "websocket id"
    ws1_id = await m.connect(ws1)
    ws2_id = await m.connect(ws2)
    assert ws1.accepted and ws2.accepted
    assert ws1.sent_json[0]["titulo"] == "websocket id"
    assert ws2.sent_json[0]["titulo"] == "websocket id"
    assert isinstance(ws1_id, str) and isinstance(ws2_id, str)

    # set_game y broadcast (string global + dict por sala → serializado a texto)
    m.set_game(ws1_id, "G1")
    m.set_game(ws2_id, "G2")
    await m.broadcast("hola a todos")           # global
    await m.broadcast({"solo": "G1"}, "G1")     # a G1
    await m.broadcast({"solo": "G2"}, "G2")     # a G2

    assert "hola a todos" in ws1.sent_text and "hola a todos" in ws2.sent_text
    assert any('"solo": "G1"' in t for t in ws1.sent_text)
    assert any('"solo": "G2"' in t for t in ws2.sent_text)

    # send directo
    await m.send({"ok": True}, ws2_id)
    assert any(j.get("ok") is True for j in ws2.sent_json)

    # desconectar limpia la conexión y cierra el socket
    await m.disconnect(ws1)
    assert ws1.closed is True
    assert all(w is not ws1 for (_, _, w) in m.connections)

    # send a un ws inexistente no debe romper
    await m.send({"noop": 1}, "no-exists")


@pytest.mark.asyncio
async def test_manager_casos_borde_sin_conexiones_y_desconectar_desconocido():
    m = ConnectionManager()

    # broadcast sin conexiones no debe fallar
    await m.broadcast("nadie escucha")
    await m.broadcast({"x": 1}, game_id=None)

    # desconectar un websocket que nunca se conectó: no error
    fake = FakeWebSocket("ghost")
    await m.disconnect(fake)

    # set_game con ws_id inexistente: no explota
    m.set_game("no-exists", "G1")

    # send con socket cerrado: la excepción se traga
    ws = FakeWebSocket("ws-closed")
    ws_id = await m.connect(ws)
    ws.closed = True
    await m.send({"ignored": True}, ws_id)


# ==================== Tests de reconnect_logic ====================

@pytest.mark.asyncio
async def test_reconnect_logic_exito_envia_reconnect_state(db, monkeypatch):
    # Stubs de snapshot y mano
    monkeypatch.setattr(reconnect_mod, "get_game_started_logic", lambda gid, _db: {"snap": "started"})
    monkeypatch.setattr(reconnect_mod, "get_lobby_logic", lambda gid, _db: {"snap": "lobby"})
    monkeypatch.setattr(reconnect_mod, "get_player_hand_logic", lambda pid, gid, _db: {"hand": [{"card_id": 42}]})

    # Seed mínimo
    game = mk_game(1001, turn_player_id=7, state="in_progress", event_active=None)
    player = mk_player(7, 1001, name="Alice")
    db.add_all([game, player]); db.commit()
    db.add(Secret(game_id=1001, player_id=7, card_type="secret", description="S", revealed=True))
    s = Sets(game_id=1001, player_id=7, detective_type="red", status="played", cards_required=3)
    db.add(s); db.commit()
    c = Card(game_id=1001, player_id=None, card_type="detective", description="10", discarded=False)
    db.add(c); db.commit()
    db.add(SetCards(set_id=s.set_id, card_id=c.card_id)); db.commit()

    # Manager fake captura set_game y send
    log = {}
    class FakeMgr:
        def set_game(self, ws_id, gid): log["set_game"] = (ws_id, gid)
        async def send(self, payload, ws_id): log.setdefault("msgs", []).append(("send", ws_id, payload))
        async def broadcast(self, payload, gid): log.setdefault("msgs", []).append(("broadcast", gid, payload))

    monkeypatch.setattr(reconnect_mod, "manager", FakeMgr())

    res = await reconnect_mod.reconnect_logic(player_id=7, game_id=1001, ws_id="WS-OK", db=db)
    assert res["reconnected"] is True
    assert log["set_game"] == ("WS-OK", "1001")
    # Validar payload enviado
    sent = [m for m in log["msgs"] if m[0] == "send"][0][2]
    assert sent["titulo"] == "reconnect_state"
    assert sent["datos"]["game"]["id"] == 1001
    assert sent["datos"]["player"]["id"] == 7
    assert sent["datos"]["player"]["hand"] == [{"card_id": 42}]


@pytest.mark.asyncio
async def test_reconnect_logic_game_y_player_no_existen_devuelve_404(db, monkeypatch):
    # Stubs para que no fallen por otras capas
    monkeypatch.setattr(reconnect_mod, "get_game_started_logic", lambda gid, _db: {})
    monkeypatch.setattr(reconnect_mod, "get_lobby_logic", lambda gid, _db: {})
    monkeypatch.setattr(reconnect_mod, "get_player_hand_logic", lambda pid, gid, _db: {"hand": []})

    # Game inexistente
    with pytest.raises(Exception) as e1:
        await reconnect_mod.reconnect_logic(player_id=1, game_id=9999, ws_id="X", db=db)
    assert "Partida no encontrada" in str(e1.value)

    # Crear game pero no el player
    game = mk_game(2002, turn_player_id=3)
    db.add(game); db.commit()
    with pytest.raises(Exception) as e2:
        await reconnect_mod.reconnect_logic(player_id=999, game_id=2002, ws_id="Y", db=db)
    assert "Jugador no encontrado" in str(e2.value)


@pytest.mark.asyncio
async def test_reconnect_logic_fallback_broadcast_sin_send(db, monkeypatch):
    # Stubs
    monkeypatch.setattr(reconnect_mod, "get_game_started_logic", lambda gid, _db: {"snap": "started"})
    monkeypatch.setattr(reconnect_mod, "get_lobby_logic", lambda gid, _db: {"snap": "lobby"})
    monkeypatch.setattr(reconnect_mod, "get_player_hand_logic", lambda pid, gid, _db: {"hand": []})

    # Seed
    game = mk_game(3003, turn_player_id=8)
    player = mk_player(8, 3003, name="Bob")
    db.add_all([game, player]); db.commit()
    db.add(Secret(game_id=3003, player_id=8, card_type="secret", description="S3", revealed=False))
    db.add(Sets(game_id=3003, player_id=8, detective_type="blue", status="played", cards_required=3))
    db.commit()

    log = {}
    class NoSendMgr:
        def set_game(self, ws_id, gid): log["set_game"] = (ws_id, gid)
        async def broadcast(self, payload, gid): log["broadcast"] = (gid, payload)

    monkeypatch.setattr(reconnect_mod, "manager", NoSendMgr())

    res = await reconnect_mod.reconnect_logic(player_id=8, game_id=3003, ws_id="WS-B", db=db)
    assert res["reconnected"] is True
    assert log["set_game"] == ("WS-B", "3003")
    assert log["broadcast"][0] == "3003"
    assert log["broadcast"][1]["titulo"] == "reconnect_state"
