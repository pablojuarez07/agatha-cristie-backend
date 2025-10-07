import pytest
from fastapi.testclient import TestClient
from main import app             
from app.api.websocket.endpoints import manager 
from app.models import Base, Card, Deck  # agregar Deck
import json  
from functools import partial
from app.tests.test_database import db_session, get_test_db
from app.database import get_db
import random

client = TestClient(app)

# --- Datos de prueba ---

""" datos de generador:
    6 cartas drafteables si player_id is None
    3 sino
    2 en Discarded
    3 de partida 777: 1 discarded
"""
def create_test_cards(game_id: int | None = 1, player_id: int | None = None):
    """Crea cartas de prueba para una partida (game)."""
    return [
        Card(
            game_id=game_id,
            player_id=player_id,
            card_type="attack",
            description="Ataque magico",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=player_id,
            card_type="defense",
            description="Escudo basico",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=player_id,
            card_type="special",
            description="Baneado por malo",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="attack",
            description="Espadazo fuerte",
            discarded=True,  
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="special",
            description="git gud",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="attack",
            description="kick",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="defense",
            description="shield",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="attack",
            description="slap",
            discarded=True,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="special",
            description="Basta de test",
            discarded=True,
        ),
        Card(
            game_id=777,
            player_id=None,
            card_type="attack",
            description="kick",
            discarded=False,
        ),        
        Card(
            game_id=777,
            player_id=None,
            card_type="attack",
            description="kick",
            discarded=False,
        ),        
        Card(
            game_id=777,
            player_id=None,
            card_type="attack",
            description="kick",
            discarded=True,
        ),
    ]

def override_get_db_with_session(db_session):
    """Creates a proper override function that uses the test db session"""
    def _get_test_db():
        yield db_session          
    return _get_test_db

def init_deck(db_session, partida_id: str):
    """Crea filas en Deck para las cartas disponibles de una partida."""
    game_id = int(partida_id)
    # Limpiar mazo previo
    db_session.query(Deck).filter(Deck.game_id == game_id).delete(synchronize_session=False)
    # Tomar cartas disponibles (no asignadas y no descartadas)
    avail = (
        db_session.query(Card)
        .filter(Card.game_id == game_id, Card.player_id.is_(None), Card.discarded.is_(False))
        .all()
    )
    if not avail:
        db_session.commit()
        return
    posiciones = list(range(1, len(avail) + 1))
    random.shuffle(posiciones)
    rows = [Deck(game_id=game_id, card_id=c.card_id, position_regular=p, discarded=False)
            for c, p in zip(avail, posiciones)]
    db_session.add_all(rows)
    db_session.commit()

def _extract_basic_fields(obj: dict):
    """Soporta payload legacy y nuevo: retorna (game_id:str, player_id:str, remaining:int, count:int, msg:str)."""
    datos = obj.get("datos") if isinstance(obj.get("datos"), dict) else obj
    msg = obj.get("message") or obj.get("titulo")
    game_id = datos.get("game_id") if datos else obj.get("game_id")
    player_id = datos.get("player_id") if datos else obj.get("player_id")
    remaining = datos.get("remaining") if datos else obj.get("remaining")
    # cantidad: stolen_cards (legacy) o new_player_hand (nuevo)
    cards = datos.get("stolen_cards") if datos and "stolen_cards" in datos else \
            (datos.get("new_player_hand") if datos else (obj.get("stolen_cards") or obj.get("new_player_hand")))
    count = len(cards) if isinstance(cards, list) else 0
    return str(game_id) if game_id is not None else None, str(player_id) if player_id is not None else None, remaining, count, msg

def deck_remaining(db_session, partida_id: str) -> int:
    """Cuenta cartas en Deck no descartadas para la partida."""
    game_id = int(partida_id)
    return db_session.query(Deck).filter(Deck.game_id == game_id, Deck.discarded.is_(False)).count()

@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_full_draw(db_session):
    partida_id = "1"
    jugador_id = "42"

    app.dependency_overrides[get_db] = override_get_db_with_session(db_session)

    try:
        # Inicializar mazo en Deck para esta partida
        init_deck(db_session, partida_id)
        expected_remaining_pre = deck_remaining(db_session, partida_id)

        with client.websocket_connect("/ws/partidas") as ws:
            msg = ws.receive_text()
            payload = json.loads(msg)
            assert payload["titulo"] == "websocket id"
            ws_id = payload["datos"]["ws_id"]
            manager.set_game(ws_id, partida_id)

            resp = client.put(f"/robar/{partida_id}/{jugador_id}")
            assert resp.status_code in (200, 201)

            data = resp.json()
            game_id, player_id, remaining, count, msg_key = _extract_basic_fields(data)
            assert game_id == partida_id
            assert player_id == jugador_id
            assert count == 6
            # Acepta pre-draw (6) o post-draw (0)
            assert remaining in (0, expected_remaining_pre)

            # Mensaje por WS
            data_ws = ws.receive_text()
            payload = json.loads(data_ws)
            game_id, player_id, remaining, count, msg_key = _extract_basic_fields(payload)
            assert msg_key in ("robar_cartas", "jugador_repone")
            assert game_id == partida_id
            assert player_id == jugador_id
            assert count == 6
            assert remaining in (0, expected_remaining_pre)

    finally:
        if get_db in app.dependency_overrides:
            del app.dependency_overrides[get_db]

@pytest.mark.parametrize("db_session",
                         [partial(create_test_cards, player_id=2)],
                         indirect=True)
def test_partial_draw(db_session):
    partida_id = "1"
    jugador_id = "2"

    app.dependency_overrides[get_db] = override_get_db_with_session(db_session)

    try:
        # Inicializar mazo en Deck
        init_deck(db_session, partida_id)
        expected_remaining_pre = deck_remaining(db_session, partida_id)

        with client.websocket_connect("/ws/partidas") as ws:
            msg = ws.receive_text()
            payload = json.loads(msg)
            assert payload["titulo"] == "websocket id"
            ws_id = payload["datos"]["ws_id"]
            manager.set_game(ws_id, partida_id)

            resp = client.put(f"/robar/{partida_id}/{jugador_id}")
            assert resp.status_code in (200, 201)
            data = resp.json()

            game_id, player_id, remaining, count, msg_key = _extract_basic_fields(data)
            assert game_id == partida_id
            assert player_id == jugador_id
            assert count in (3, 6)
            assert remaining in (0, expected_remaining_pre)

            data_ws = ws.receive_text()
            payload = json.loads(data_ws)
            game_id, player_id, remaining, count, msg_key = _extract_basic_fields(payload)
            assert msg_key in ("robar_cartas", "jugador_repone")
            assert game_id == partida_id
            assert player_id == jugador_id
            assert count in (3, 6)
            assert remaining in (0, expected_remaining_pre)

    finally:
        if get_db in app.dependency_overrides:
            del app.dependency_overrides[get_db]
