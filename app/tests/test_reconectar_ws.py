import pytest
from datetime import date
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from pathlib import Path

from app.database import Base
from app.models import Game, Player, Secret, Sets, SetCards, Card
from app.api.websocket import endpoints as ws_endpoints
from app.api.websocket import reconnect as ws_reconnect
from app.api.websocket import manager as ws_manager_mod


@pytest.fixture
def db_session(tmp_path):
    # Usar SQLite de archivo para que el hilo del WS vea las mismas tablas
    db_path: Path = tmp_path / "ws_tests.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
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


def build_test_app_and_client():
    app = FastAPI()
    app.include_router(ws_endpoints.websocket_router)
    client = TestClient(app)
    return app, client


@pytest.mark.asyncio
async def test_reconnect_logic_ok_in_progress(db_session, monkeypatch):
    # Snapshot y mano controlados para no depender de otras capas
    monkeypatch.setattr(ws_reconnect, "get_game_started_logic", lambda gid, _db: {"snap": "started"})
    monkeypatch.setattr(ws_reconnect, "get_lobby_logic", lambda gid, _db: {"snap": "lobby"})
    monkeypatch.setattr(ws_reconnect, "get_player_hand_logic", lambda pid, gid, _db: {"hand": [{"card_id": 999}]})

    # Seed
    game = mk_game(7001, turn_player_id=10, state="in_progress", event_active="card_trade")
    player = mk_player(10, 7001, name="Alice")
    db_session.add_all([game, player])
    db_session.commit()

    # Secret y set válidos
    secret = Secret(game_id=7001, player_id=10, card_type="secret", description="S1", revealed=True)
    set_row = Sets(game_id=7001, player_id=10, detective_type="red", status="played", cards_required=3)
    db_session.add_all([secret, set_row])
    db_session.commit()

    c_in_set = Card(game_id=7001, player_id=None, card_type="detective", description="12", discarded=False)
    db_session.add(c_in_set)
    db_session.commit()
    db_session.add(SetCards(set_id=set_row.set_id, card_id=c_in_set.card_id))
    db_session.commit()

    # Manager fake para capturar envío directo (cobertura reconnect.py con 'send')
    sent = {}
    class FakeMgr:
        def set_game(self, ws_id, gid): sent["set_game"] = (ws_id, gid)
        async def send(self, payload, ws_id): sent.setdefault("msgs", []).append(("send", ws_id, payload))
        async def broadcast(self, payload, gid): sent.setdefault("msgs", []).append(("broadcast", gid, payload))

    monkeypatch.setattr(ws_reconnect, "manager", FakeMgr())

    res = await ws_reconnect.reconnect_logic(player_id=10, game_id=7001, ws_id="WS-1", db=db_session)
    assert res["reconnected"] is True
    assert sent["set_game"] == ("WS-1", "7001")
    # Se envía reconnect_state al socket
    assert any(msg[0] == "send" and msg[1] == "WS-1" and msg[2]["titulo"] == "reconnect_state" for msg in sent["msgs"])


@pytest.mark.asyncio
async def test_reconnect_logic_broadcast_fallback(db_session, monkeypatch):
    # Cuando el manager no tiene 'send', debe usar broadcast
    monkeypatch.setattr(ws_reconnect, "get_game_started_logic", lambda gid, _db: {"snap": "started"})
    monkeypatch.setattr(ws_reconnect, "get_lobby_logic", lambda gid, _db: {"snap": "lobby"})
    monkeypatch.setattr(ws_reconnect, "get_player_hand_logic", lambda pid, gid, _db: {"hand": []})

    game = mk_game(9001, turn_player_id=77)
    player = mk_player(77, 9001, name="Bob")
    db_session.add_all([game, player]); db_session.commit()

    # Secret/Set mínimos
    db_session.add(Secret(game_id=9001, player_id=77, card_type="secret", description="S", revealed=False))
    db_session.add(Sets(game_id=9001, player_id=77, detective_type="blue", status="played", cards_required=3))
    db_session.commit()

    hits = {}
    class NoSendMgr:
        def set_game(self, ws_id, gid): hits["set_game"] = (ws_id, gid)
        async def broadcast(self, payload, gid): hits["broadcast"] = (gid, payload)

    monkeypatch.setattr(ws_reconnect, "manager", NoSendMgr())
    res = await ws_reconnect.reconnect_logic(player_id=77, game_id=9001, ws_id="WS-X", db=db_session)
    assert res["reconnected"] is True
    assert hits["set_game"] == ("WS-X", "9001")
    assert hits["broadcast"][0] == "9001"
    assert hits["broadcast"][1]["titulo"] == "reconnect_state"


def _mount_test_app_with_session(monkeypatch, db_session):
    # Inyectar la sesión directamente en el endpoint si usa db_dependency
    monkeypatch.setattr(ws_endpoints, "db_dependency", db_session)
    # Si tu endpoint estuviera usando SessionLocal(), mantener este fallback:
    class _Factory:
        def __call__(self):
            return db_session
    monkeypatch.setattr(ws_endpoints, "SessionLocal", _Factory(), raising=False)
    # Limpiar conexiones del manager singleton
    ws_manager_mod.manager.connections = []
    return build_test_app_and_client()


def _seed_minimal_game(db_session, gid=1, pid=6):
    game = mk_game(gid, turn_player_id=pid, state="in_progress", event_active=None)
    player = mk_player(pid, gid, name="Tester")
    db_session.add_all([game, player])
    db_session.commit()
    # También un secret y set para atravesar ramas en reconnect
    sec = Secret(game_id=gid, player_id=pid, card_type="secret", description="S2", revealed=False)
    sett = Sets(game_id=gid, player_id=pid, detective_type="blue", status="played", cards_required=3)
    db_session.add_all([sec, sett]); db_session.commit()
    card = Card(game_id=gid, player_id=None, card_type="detective", description="10", discarded=False)
    db_session.add(card); db_session.commit()
    db_session.add(SetCards(set_id=sett.set_id, card_id=card.card_id)); db_session.commit()


def _stub_snapshots(monkeypatch):
    monkeypatch.setattr(ws_reconnect, "get_game_started_logic", lambda gid, _db: {"snap": "started"})
    monkeypatch.setattr(ws_reconnect, "get_lobby_logic", lambda gid, _db: {"snap": "lobby"})
    monkeypatch.setattr(ws_reconnect, "get_player_hand_logic", lambda pid, gid, _db: {"hand": [{"card_id": 1}]})


def test_ws_reconnect_endpoint_success(db_session, monkeypatch):
    _stub_snapshots(monkeypatch)
    _seed_minimal_game(db_session, gid=1, pid=6)
    app, client = _mount_test_app_with_session(monkeypatch, db_session)

    with client.websocket_connect("/ws/partidas") as ws:
        first = ws.receive_json()
        assert first["titulo"] == "websocket id"

        ws.send_json({"action": "reconnect", "game_id": 1, "player_id": 6})

        # Leer el primer mensaje y decidir si esperar un segundo o fallar con detalle
        msg1 = ws.receive_json()
        if msg1["titulo"] == "reconnect_error":
            pytest.fail(f"reconnect_error inesperado: {msg1['datos']}")

        if msg1["titulo"] == "reconnect_ok":
            msg2 = ws.receive_json()
            assert msg2["titulo"] == "reconnect_state"
            datos = msg2["datos"]
        else:
            assert msg1["titulo"] == "reconnect_state"
            datos = msg1["datos"]

        assert datos["game"]["id"] == 1
        assert datos["player"]["id"] == 6
        assert "hand" in datos["player"]


def test_ws_reconnect_endpoint_errors(db_session, monkeypatch):
    _stub_snapshots(monkeypatch)
    app, client = _mount_test_app_with_session(monkeypatch, db_session)

    with client.websocket_connect("/ws/partidas") as ws:
        _ = ws.receive_json()  # ws_id

        ws.send_json({"action": "reconnect"})
        err = ws.receive_json()
        assert err["titulo"] == "reconnect_error"
        assert "Faltan game_id" in err["datos"]["detail"]

        ws.send_json({"action": "reconnect", "game_id": "x", "player_id": "y"})
        err = ws.receive_json()
        assert err["titulo"] == "reconnect_error"
        assert "inválidos" in err["datos"]["detail"]

        # Con DB inyectada, reconnect_logic debe levantar HTTPException 404
        ws.send_json({"action": "reconnect", "game_id": 999, "player_id": 1})
        err = ws.receive_json()
        assert err["titulo"] == "reconnect_error"
        assert err["datos"]["status_code"] == 404
