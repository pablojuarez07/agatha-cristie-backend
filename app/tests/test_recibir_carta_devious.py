from datetime import date
import pytest
from unittest.mock import AsyncMock
from fastapi import HTTPException
from app.models import Game, Player, Card, Secret, Deck
from app.crud import enviar_carta_logic, robar_secreto_event_logic
pytest_plugins = ["app.tests.test_database"]

@pytest.fixture
def db(db_session):
    """Alias local al fixture db_session usado en el resto del proyecto."""
    return db_session

@pytest.mark.asyncio
async def test_enviar_devious_26_blackmailed_flujo_muestra_secreto_en_privado(db, monkeypatch):
    """
    Al enviar una devious 26:
    - Se emite 'elegir_secreto_evento' para el objetivo.
    - La devious queda descartada en Deck.
    - El secreto elegido NO se revela ni cambia de dueño (solo peek).
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    # Seed (respetando NOT NULL)
    game = Game(game_id=6001, state="in_progress", max_players=6, min_players=2, host_id=None, turn_player_id=601)
    p_from = Player(player_id=601, game_id=6001, name="From", birthday=date(2000,1,1), avatar="a.png", murderer=False, accomplice=False)
    p_to = Player(player_id=602, game_id=6001, name="To",   birthday=date(2000,1,2), avatar="b.png", murderer=False, accomplice=False)
    db.add_all([game, p_from, p_to]); db.commit()

    devious = Card(game_id=6001, player_id=601, card_type="devious", description="26", discarded=False)
    to_secret = Secret(game_id=6001, player_id=602, card_type="secret", description="6", revealed=False)
    db.add_all([devious, to_secret]); db.commit(); db.refresh(devious); db.refresh(to_secret)

    # Enviar devious
    res_send = await enviar_carta_logic({
        "game_id": 6001,
        "from_player_id": 601,
        "to_player_id": 602,
        "card_id": devious.card_id
    }, db)

    titles = [c.args[0]["titulo"] for c in mock_broadcast.await_args_list]
    assert "elegir_secreto_evento" in titles

    # Debe quedar el juego esperando la elección del objetivo
    db.refresh(game)
    assert isinstance(game.event_active, str) and "blackmailed" in game.event_active

    # Completar elección del objetivo (peek)
    mock_broadcast.reset_mock()
    res_choose = await robar_secreto_event_logic({
        "player_id": 602,
        "game_id": 6001,
        "secret_id": to_secret.secret_id
    }, db)
    assert "blackmailed" in res_choose.get("event_executed", "")

    # Verificar estado: secreto no revelado ni reasignado
    db.refresh(to_secret)
    assert to_secret.revealed is False
    assert to_secret.player_id == 602

    # La devious debe estar descartada y registrada en Deck
    db.refresh(devious)
    assert devious.discarded is True
    assert devious.player_id is None
    drow = db.query(Deck).filter(Deck.game_id == 6001, Deck.card_id == devious.card_id).first()
    assert drow and drow.discarded is True and drow.position_discard is not None


@pytest.mark.asyncio
async def test_enviar_devious_26_blackmailed_solo_objetivo_puede_elegir(db, monkeypatch):
    """
    Blackmailed: si alguien distinto del objetivo intenta elegir el secreto, debe fallar.
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    game = Game(game_id=6101, state="in_progress", max_players=6, min_players=2, host_id=None, turn_player_id=611)
    p_from = Player(player_id=611, game_id=6101, name="From", birthday=date(2000,1,1), avatar="a.png", murderer=False, accomplice=False)
    p_to = Player(player_id=612, game_id=6101, name="To",   birthday=date(2000,1,2), avatar="b.png", murderer=False, accomplice=False)
    db.add_all([game, p_from, p_to]); db.commit()

    devious = Card(game_id=6101, player_id=611, card_type="devious", description="26", discarded=False)
    to_secret = Secret(game_id=6101, player_id=612, card_type="secret", description="6", revealed=False)
    db.add_all([devious, to_secret]); db.commit(); db.refresh(devious); db.refresh(to_secret)

    await enviar_carta_logic({
        "game_id": 6101,
        "from_player_id": 611,
        "to_player_id": 612,
        "card_id": devious.card_id
    }, db)

    # Intenta elegir el FROM (no permitido)
    with pytest.raises(HTTPException):
        await robar_secreto_event_logic({
            "player_id": 611,
            "game_id": 6101,
            "secret_id": to_secret.secret_id
        }, db)


@pytest.mark.asyncio
async def test_enviar_devious_27_social_faux_pas_flujo_revela_y_actualiza_desgracia(db, monkeypatch):
    """
    Al enviar una devious 27:
    - Se solicita al objetivo elegir un secreto.
    - El secreto queda revelado.
    - La devious queda descartada en Deck.
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    game = Game(game_id=7001, state="in_progress", max_players=6, min_players=2, host_id=None, turn_player_id=701)
    p_from = Player(player_id=701, game_id=7001, name="From", birthday=date(2000,1,1), avatar="a.png", murderer=False, accomplice=False)
    p_to = Player(player_id=702, game_id=7001, name="To",   birthday=date(2000,1,2), avatar="b.png", murderer=False, accomplice=False)
    db.add_all([game, p_from, p_to]); db.commit()

    devious = Card(game_id=7001, player_id=701, card_type="devious", description="27", discarded=False)
    to_secret = Secret(game_id=7001, player_id=702, card_type="secret", description="6", revealed=False)
    db.add_all([devious, to_secret]); db.commit(); db.refresh(devious); db.refresh(to_secret)

    res_send = await enviar_carta_logic({
        "game_id": 7001,
        "from_player_id": 701,
        "to_player_id": 702,
        "card_id": devious.card_id
    }, db)

    titles = [c.args[0]["titulo"] for c in mock_broadcast.await_args_list]
    assert "elegir_secreto_evento" in titles

    # Completar: objetivo revela uno de sus secretos
    mock_broadcast.reset_mock()
    res_choose = await robar_secreto_event_logic({
        "player_id": 702,
        "game_id": 7001,
        "secret_id": to_secret.secret_id
    }, db)
    assert "social_faux_pas" in res_choose.get("event_executed", "")

    # Secreto quedó revelado
    db.refresh(to_secret)
    assert to_secret.revealed is True

    # La devious quedó descartada y en Deck
    db.refresh(devious)
    assert devious.discarded is True and devious.player_id is None
    drow = db.query(Deck).filter(Deck.game_id == 7001, Deck.card_id == devious.card_id).first()
    assert drow and drow.discarded is True and drow.position_discard is not None


@pytest.mark.asyncio
async def test_enviar_devious_27_social_faux_pas_revela_secreto_asesino(db, monkeypatch):
    """
    Social Faux Pas con secreto '3' (asesino): el secreto queda revelado.
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)
    monkeypatch.setattr("app.crud.manager.broadcast", mock_broadcast)

    game = Game(game_id=7002, state="in_progress", max_players=6, min_players=2, host_id=None, turn_player_id=711)
    p_from = Player(player_id=711, game_id=7002, name="From", birthday=date(2000,1,1), avatar="a.png", murderer=False, accomplice=False)
    p_to = Player(player_id=712, game_id=7002, name="To",   birthday=date(2000,1,2), avatar="b.png", murderer=False, accomplice=False)
    db.add_all([game, p_from, p_to]); db.commit()

    devious = Card(game_id=7002, player_id=711, card_type="devious", description="27", discarded=False)
    secret_asesino = Secret(game_id=7002, player_id=712, card_type="secret", description="3", revealed=False)
    db.add_all([devious, secret_asesino]); db.commit(); db.refresh(devious); db.refresh(secret_asesino)

    await enviar_carta_logic({
        "game_id": 7002,
        "from_player_id": 711,
        "to_player_id": 712,
        "card_id": devious.card_id
    }, db)

    mock_broadcast.reset_mock()
    res_choose = await robar_secreto_event_logic({
        "player_id": 712,
        "game_id": 7002,
        "secret_id": secret_asesino.secret_id
    }, db)
    assert "social_faux_pas" in res_choose.get("event_executed", "")
    db.refresh(secret_asesino)
    assert secret_asesino.revealed is True