import pytest
from fastapi.testclient import TestClient
from app.api.rest.endpoints import router
from fastapi import FastAPI
from unittest.mock import patch
from fastapi import HTTPException

app = FastAPI()
app.include_router(router)

@pytest.fixture
def client():
    return TestClient(app)

def test_listar_partidas(client):
    payload = [{
        "game_id": 1,
        "cant_players": 3,
        "state": "waiting",
        "max_players": 6,
        "min_players": 2,
        "host_id": 99
    }]
    with patch("app.api.rest.endpoints.get_all_games_logic", return_value=payload):
        response = client.get("/partidas")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list) and len(data) == 1
        partida = data[0]
        assert isinstance(partida, dict)
        assert "game_id" in partida
        assert "cant_players" in partida
        assert "state" in partida
        assert "max_players" in partida
        assert "min_players" in partida
        assert "host_id" in partida
        assert isinstance(partida["game_id"], int)
        assert isinstance(partida["cant_players"], int)
        assert isinstance(partida["state"], str)
        assert isinstance(partida["max_players"], int)
        assert isinstance(partida["min_players"], int)
        assert isinstance(partida["host_id"], int)

def test_listar_partidas_vacio(client):
    # Fuerza respuesta vacía desde el CRUD
    with patch("app.api.rest.endpoints.get_all_games_logic", return_value=[]):
        response = client.get("/partidas")
        assert response.status_code == 200
        data = response.json()
        assert data == []

def test_listar_partidas_con_datos(client):
    payload = [
        {
            "game_id": 1, "cant_players": 2, "state": "waiting",
            "max_players": 6, "min_players": 2, "host_id": 10
        },
        {
            "game_id": 2, "cant_players": 4, "state": "waiting",
            "max_players": 6, "min_players": 2, "host_id": 20
        },
    ]
    with patch("app.api.rest.endpoints.get_all_games_logic", return_value=payload):
        response = client.get("/partidas")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list) and len(data) == 2
        for p in data:
            assert set(["game_id","cant_players","state","max_players","min_players","host_id"]).issubset(p.keys())
            assert isinstance(p["game_id"], int)
            assert isinstance(p["cant_players"], int)
            assert isinstance(p["state"], str)
            assert isinstance(p["max_players"], int)
            assert isinstance(p["min_players"], int)
            assert isinstance(p["host_id"], int)

def test_listar_partidas_error_interno(client):
    with patch("app.api.rest.endpoints.get_all_games_logic", side_effect=HTTPException(status_code=500, detail="Error al obtener las partidas")):
        response = client.get("/partidas")
        assert response.status_code == 500
        body = response.json()
        assert "detail" in body
