import pytest
from fastapi.testclient import TestClient
from app.main import app             
from app.api.websocket.endpoints import manager 
from app.models import Base, Card
import json  
from functools import partial
from app.tests.test_database import db_session, get_test_db
from app.database import get_db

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

@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_full_draw(db_session):
    partida_id = "1"
    jugador_id = "42"

    app.dependency_overrides[get_db] = override_get_db_with_session(db_session)
    
    all_cards = db_session.query(Card).all()
        
    try:
        all_cards = db_session.query(Card).all()
                
        with client.websocket_connect("/ws/partidas") as ws:
            msg = ws.receive_text()
            payload = json.loads(msg)

            assert payload["titulo"] == "websocket id"
            ws_id = payload["datos"]["ws_id"]
            
            manager.set_game(ws_id, partida_id)

            resp = client.put(f"/robar/{partida_id}/{jugador_id}")
                        
            assert resp.status_code == 201

            data = resp.json()

            assert data["message"] == "Robar Cartas"
            assert data["game_id"] == partida_id
            assert data["player_id"] == jugador_id
            assert len(data["stolen_cards"]) == 6
            assert data["remaining"] == 0
           
            data = ws.receive_text()
           
            payload = json.loads(data)
            assert payload["message"] == "Robar Cartas"
            assert payload["game_id"] == partida_id
            assert payload["player_id"] == jugador_id
            assert len(payload["stolen_cards"]) == 6
            assert payload["remaining"] == 0

    finally:
        # Clean up the override after the test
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
        with client.websocket_connect("/ws/partidas") as ws:
            msg = ws.receive_text()
            payload = json.loads(msg)

            assert payload["titulo"] == "websocket id"
            ws_id = payload["datos"]["ws_id"]
            
            manager.set_game(ws_id, partida_id)

            resp = client.put(f"/robar/{partida_id}/{jugador_id}")

            assert resp.status_code == 201
            data = resp.json()

            assert data["message"] == "Robar Cartas"
            assert data["game_id"] == partida_id
            assert data["player_id"] == jugador_id
            assert len(data["stolen_cards"]) == 3
            assert data["remaining"] == 0

            data = ws.receive_text()
           
            payload = json.loads(data)

            assert payload["message"] == "Robar Cartas"        
            assert payload["game_id"] == partida_id
            assert payload["player_id"] == jugador_id
            assert len(payload["stolen_cards"]) == 3
            assert payload["remaining"] == 0

    finally:
        # Clean up the override after the test
        if get_db in app.dependency_overrides:
            del app.dependency_overrides[get_db]
