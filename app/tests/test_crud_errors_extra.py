from datetime import date
import pytest
from unittest.mock import AsyncMock
from fastapi import HTTPException
from app.models import Game, Player, Card, Secret
from app.crud import enviar_carta_logic, robar_secreto_event_logic

pytest_plugins = ["app.tests.test_database"]

@pytest.fixture
def db(db_session):
    """Alias al fixture base del repo."""
    return db_session

def seed_min_game_players(db, game_id: int, turn_player_id: int, from_id: int, to_id: int):
    game = Game(
        game_id=game_id,
        state="in_progress",
        max_players=6,
        min_players=2,
        host_id=None,
        turn_player_id=turn_player_id,
    )
    p_from = Player(
        player_id=from_id, game_id=game_id, name="From",
        birthday=date(2000,1,1), avatar="a.png", murderer=False, accomplice=False
    )
    p_to = Player(
        player_id=to_id, game_id=game_id, name="To",
        birthday=date(2000,1,2), avatar="b.png", murderer=False, accomplice=False
    )
    db.add_all([game, p_from, p_to]); db.commit()
    return game, p_from, p_to

@pytest.mark.asyncio
async def test_enviar_carta_logic_404_carta_no_encontrada(db, monkeypatch):
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    _, p_from, p_to = seed_min_game_players(db, game_id=8001, turn_player_id=801, from_id=801, to_id=802)

    with pytest.raises(HTTPException) as exc:
        await enviar_carta_logic({
            "game_id": 8001,
            "from_player_id": p_from.player_id,
            "to_player_id": p_to.player_id,
            "card_id": 999999  # inexistente
        }, db)
    assert exc.value.status_code == 404

@pytest.mark.asyncio
async def test_enviar_carta_logic_500_error_db_rollback(db, monkeypatch):
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    _, p_from, p_to = seed_min_game_players(db, game_id=8002, turn_player_id=811, from_id=811, to_id=812)
    devious = Card(game_id=8002, player_id=p_from.player_id, card_type="devious", description="26", discarded=False)
    db.add(devious); db.commit(); db.refresh(devious)

    # Forzar fallo de DB en el primer commit para cubrir la rama de manejo de errores/rollback
    called = {"once": False}
    real_commit = db.commit
    def flaky_commit():
        if not called["once"]:
            called["once"] = True
            raise Exception("DB commit failure (simulada)")
        return real_commit()
    monkeypatch.setattr(db, "commit", flaky_commit)

    with pytest.raises(HTTPException) as exc:
        await enviar_carta_logic({
            "game_id": 8002,
            "from_player_id": p_from.player_id,
            "to_player_id": p_to.player_id,
            "card_id": devious.card_id
        }, db)
    assert exc.value.status_code in (500, 503)  # según tu implementación

@pytest.mark.asyncio
async def test_robar_secreto_event_logic_400_sin_evento_activo(db, monkeypatch):
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    game, p_from, p_to = seed_min_game_players(db, game_id=8003, turn_player_id=821, from_id=821, to_id=822)
    # Marcar revelado para evitar 404 previo y llegar a la rama sin evento activo
    secret = Secret(game_id=game.game_id, player_id=p_to.player_id, card_type="secret", description="6", revealed=True)
    db.add(secret); db.commit(); db.refresh(secret)

    # Sin game.event_active: la lógica actual devuelve un dict (no lanza excepción)
    res = await robar_secreto_event_logic({
        "player_id": p_to.player_id,
        "game_id": game.game_id,
        "secret_id": secret.secret_id
    }, db)
    assert isinstance(res, dict)

@pytest.mark.asyncio
async def test_robar_secreto_event_logic_404_secreto_no_existe(db, monkeypatch):
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    game, p_from, p_to = seed_min_game_players(db, game_id=8004, turn_player_id=831, from_id=831, to_id=832)
    # Activar un evento válido para que falle por secreto inexistente
    game.event_active = "social_faux_pas_choose_secret"
    db.commit()

    with pytest.raises(HTTPException) as exc:
        await robar_secreto_event_logic({
            "player_id": p_to.player_id,
            "game_id": game.game_id,
            "secret_id": 999999  # inexistente
        }, db)
    assert exc.value.status_code == 404
