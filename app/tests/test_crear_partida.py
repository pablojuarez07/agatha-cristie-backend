import pytest
from fastapi.testclient import TestClient
from app.api.rest.endpoints import router
from fastapi import FastAPI

app = FastAPI()
app.include_router(router)

@pytest.fixture
def client():
    return TestClient(app)

def test_crear_partida(client):
    ws_id = "test-ws-id"
    body = {
        "game": {
            "max_players": 4,
            "min_players": 2
        },
        "player": {
            "name": "Ramiro",
            "birthday": "2025-09-24",
            "avatar": "avatar.png"
        }
    }
    response = client.post(f"/crear_partida/{ws_id}", json=body)
    assert response.status_code == 201
    data = response.json()
    assert "player_id" in data
    assert data["player_name"] == "Ramiro"
    assert data["avatar"] == "avatar.png"
    assert data["birthday"] == "2025-09-24"
    assert "game_id" in data
    assert data["max_players"] == 4
    assert data["min_players"] == 2
    assert data["state"] == "waiting"
    