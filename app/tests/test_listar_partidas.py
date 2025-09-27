import pytest
from fastapi.testclient import TestClient
from app.api.rest.endpoints import router
from fastapi import FastAPI

app = FastAPI()
app.include_router(router)

@pytest.fixture
def client():
    return TestClient(app)

def test_listar_partidas(client):
    response = client.get("/partidas")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    if data:
        partida = data[0]
        assert isinstance(partida, dict)
        assert "game_id" in partida
        assert "cant_players" in partida
        assert "state" in partida
        assert "max_players" in partida
        assert "min_players" in partida
        assert isinstance(partida["game_id"], int)
        assert isinstance(partida["cant_players"], int)
        assert isinstance(partida["state"], str)
        assert isinstance(partida["max_players"], int)
        assert isinstance(partida["min_players"], int)
