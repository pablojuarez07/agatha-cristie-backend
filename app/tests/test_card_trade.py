import asyncio
import pytest
from unittest.mock import AsyncMock

from app.models import Game, Player, Card, Deck, Secret
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from datetime import date
from typing import Optional

from app.crud import (
    play_card_trade,
    choose_player_event_logic,
    process_card_selection_logic,
    enviar_carta_logic,
)

# Fixture de DB local para estos tests
@pytest.fixture
def db():
    # Engine SQLite en memoria (una DB limpia por test)
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    # Crear todas las tablas (asegúrate de haber importado app.models antes)
    Base.metadata.create_all(bind=engine)
    try:
        session = TestingSessionLocal()
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def mk_player(player_id: int, game_id: int, name: str) -> Player:
    # Ajustá estos campos si tu modelo requiere otros NOT NULL
    return Player(
        player_id=player_id,
        game_id=game_id,
        name=name,
        birthday=date(1990, 1, 1),
        avatar="",
        murderer=False,
        accomplice=False,
        social_disgrace=False,
    )


def mk_game(
    game_id: int,
    turn_player_id: int,
    *,
    state: str = "in_progress",
    max_players: int = 6,
    min_players: int = 2,
    host_id: Optional[int] = None,
    event_active: Optional[str] = None,
):
    return Game(
        game_id=game_id,
        state=state,
        max_players=max_players,
        min_players=min_players,
        host_id=host_id or turn_player_id,
        turn_player_id=turn_player_id,
        event_active=event_active,
    )


@pytest.mark.asyncio
async def test_card_trade_flujo_completo_happy_path(db, monkeypatch):
    """
    Flujo completo:
    - Actor juega Card Trade (21) -> WS elegir_jugador_evento
    - Actor elige jugador objetivo -> WS elegir_carta_evento con manos y pairs
    - Ambos jugadores eligen carta -> WS carta_a_enviar_seleccionada
    - Envío de cartas (2 veces) -> WS carta_enviada y jugador_descarta (una sola vez)
    - Estado final: cartas intercambiadas y evento 21 descartado
    """
    # Mock WS
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)

    # Seed Game y Players
    game = mk_game(1001, turn_player_id=10, event_active=None)
    actor = mk_player(10, 1001, "Actor")
    target = mk_player(11, 1001, "Target")
    db.add_all([game, actor, target])
    db.commit()

    # Seed cartas:
    # - Evento Card Trade (21) en mano del actor
    ev_trade = Card(
        game_id=1001, player_id=10, card_type="event", description="21", discarded=False
    )
    # - Carta de actor (detective) y carta de target (detective)
    actor_card = Card(
        game_id=1001, player_id=10, card_type="detective", description="11", discarded=False
    )
    target_card = Card(
        game_id=1001, player_id=11, card_type="detective", description="12", discarded=False
    )
    db.add_all([ev_trade, actor_card, target_card])
    db.commit()
    db.refresh(ev_trade)
    db.refresh(actor_card)
    db.refresh(target_card)

    # 1) Actor juega Card Trade
    res_play = await play_card_trade(actor.player_id, game.game_id, ev_trade.card_id, db)
    assert res_play["event_name"] == "card_trade"
    # WS: elegir_jugador_evento
    assert mock_broadcast.await_count >= 1
    payload, channel = mock_broadcast.await_args.args
    assert channel == str(game.game_id)
    assert payload["titulo"] == "elegir_jugador_evento"
    assert payload["datos"]["actor_player_id"] == actor.player_id
    assert payload["datos"]["event_card_id"] == ev_trade.card_id

    # 2) Actor elige al target
    mock_broadcast.reset_mock()
    res_choose = await choose_player_event_logic(
        {
            "player_id": actor.player_id,
            "game_id": game.game_id,
            "target_player_id": target.player_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )
    assert res_choose["event_executed"] in ("card_trade", "card_trade_choose_player")
    # WS: elegir_carta_evento con manos y pairs
    assert mock_broadcast.await_count == 1
    payload, channel = mock_broadcast.await_args.args
    assert payload["titulo"] == "elegir_cartas"
    datos = payload["datos"]
    assert datos["event_name"] == "card_trade"
    assert {"from_player_id": actor.player_id, "to_player_id": target.player_id} in datos["pairs"]
    assert {"from_player_id": target.player_id, "to_player_id": actor.player_id} in datos["pairs"]
    # players_choices debe incluir las manos de ambos
    pcs = {pc["player_id"]: pc for pc in datos["players_choices"]}
    assert actor.player_id in pcs and target.player_id in pcs
    assert any(c["card_id"] == actor_card.card_id for c in pcs[actor.player_id]["hand"])
    assert any(c["card_id"] == target_card.card_id for c in pcs[target.player_id]["hand"])

    # 3) Ambos eligen carta para enviar (no mueve aún)
    mock_broadcast.reset_mock()
    res_sel_actor = await process_card_selection_logic(
        {
            "player_id": actor.player_id,
            "game_id": game.game_id,
            "selected_card_id": actor_card.card_id,
            "event_name": "card_trade",
            "to_player_id": target.player_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )
    assert "card_trade_select_card" in res_sel_actor["event_executed"]
    # WS: carta_a_enviar_seleccionada (actor)
    assert mock_broadcast.await_count == 1
    p1, _ = mock_broadcast.await_args.args
    assert p1["titulo"] == "enviar_carta"
    assert p1["datos"]["player_id"] == actor.player_id
    assert p1["datos"]["to_player_id"] == target.player_id

    # Target elige su carta
    mock_broadcast.reset_mock()
    res_sel_target = await process_card_selection_logic(
        {
            "player_id": target.player_id,
            "game_id": game.game_id,
            "selected_card_id": target_card.card_id,
            "event_name": "card_trade",
            "to_player_id": actor.player_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )
    assert "card_trade_select_card" in res_sel_target["event_executed"]
    # WS: carta_a_enviar_seleccionada (target)
    assert mock_broadcast.await_count == 1
    p2, _ = mock_broadcast.await_args.args
    assert p2["titulo"] == "enviar_carta"
    assert p2["datos"]["player_id"] == target.player_id
    assert p2["datos"]["to_player_id"] == actor.player_id

    # 4) Enviar cartas (mueve y descarta el evento al final una sola vez)
    mock_broadcast.reset_mock()
    res_send_a = await enviar_carta_logic(
        {
            "game_id": game.game_id,
            "from_player_id": actor.player_id,
            "to_player_id": target.player_id,
            "card_id": actor_card.card_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )
    assert res_send_a["is_devious"] is False
    # DB: carta del actor ahora pertenece al target
    db.refresh(actor_card)
    assert actor_card.player_id == target.player_id

    # Aún no movimos la carta del target; el evento ya puede estar descartado
    # WS: carta_enviada y jugador_descarta (por el descarte del evento)
    # Puede haber más de un broadcast por estado de manos; verificamos al menos los títulos
    titles = [call.args[0]["titulo"] for call in mock_broadcast.await_args_list]
    assert "carta_enviada" in titles
    assert "jugador_descarta" in titles

    # La carta de evento debe quedar descartada
    ev_in_db = (
        db.query(Card)
        .filter(Card.card_id == ev_trade.card_id)
        .first()
    )
    assert ev_in_db.discarded is True
    assert ev_in_db.player_id is None

    # Enviar carta del target hacia el actor (completa el intercambio cruzado)
    mock_broadcast.reset_mock()
    res_send_b = await enviar_carta_logic(
        {
            "game_id": game.game_id,
            "from_player_id": target.player_id,
            "to_player_id": actor.player_id,
            "card_id": target_card.card_id,
            # event_card_id opcional acá; ya fue descartado
        },
        db,
    )
    db.refresh(target_card)
    assert target_card.player_id == actor.player_id
    # WS: carta_enviada otra vez
    titles2 = [call.args[0]["titulo"] for call in mock_broadcast.await_args_list]
    assert "carta_enviada" in titles2


@pytest.mark.asyncio
async def test_card_trade_envio_devious_no_agrega_a_receptor(db, monkeypatch):
    """
    Si el actor envía una carta devious, no debe agregarse a la mano del receptor.
    Se debe emitir carta_devious_enviada.
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)

    # Seed Game/Players
    game = mk_game(1002, turn_player_id=20, event_active=None)
    actor = mk_player(20, 1002, "Actor")
    target = mk_player(21, 1002, "Target")
    db.add_all([game, actor, target])
    db.commit()

    # Evento 21 + devious en mano del actor, y una detective en target
    ev_trade = Card(
        game_id=1002, player_id=20, card_type="event", description="21", discarded=False
    )
    devious = Card(
        game_id=1002, player_id=20, card_type="devious", description="26", discarded=False
    )
    target_det = Card(
        game_id=1002, player_id=21, card_type="detective", description="11", discarded=False
    )
    # Agregar al menos un secreto no revelado al target para que Blackmailed funcione
    target_secret = Secret(
        game_id=1002,
        player_id=21,
        card_type="secret",
        description="S1",
        revealed=False,
    )
    db.add_all([ev_trade, devious, target_det, target_secret])
    db.commit()
    db.refresh(ev_trade)
    db.refresh(devious)

    # Jugar Card Trade y elegir jugador
    await play_card_trade(actor.player_id, game.game_id, ev_trade.card_id, db)
    await choose_player_event_logic(
        {
            "player_id": actor.player_id,
            "game_id": game.game_id,
            "target_player_id": target.player_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )

    # Seleccionar carta devious del actor
    await process_card_selection_logic(
        {
            "player_id": actor.player_id,
            "game_id": game.game_id,
            "selected_card_id": devious.card_id,
            "event_name": "card_trade",
            "to_player_id": target.player_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )

    # Enviar carta devious
    mock_broadcast.reset_mock()
    res_send = await enviar_carta_logic(
        {
            "game_id": game.game_id,
            "from_player_id": actor.player_id,
            "to_player_id": target.player_id,
            "card_id": devious.card_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )
    # Validar efectos sin usar clave is_devious
    db.refresh(devious)
    assert devious.player_id is None  # salió de la mano, no pasó al target
    titles = [call.args[0]["titulo"] for call in mock_broadcast.await_args_list]
    assert "carta_devious_enviada" in titles
    # El evento ya debería quedar descartado
    ev_db = db.query(Card).filter(Card.card_id == ev_trade.card_id).first()
    assert ev_db.discarded is True


@pytest.mark.asyncio
async def test_card_trade_enviar_carta_a_si_mismo_falla(db):
    """
    Enviar carta a uno mismo debe dar 400.
    """
    # Seed
    game = mk_game(1003, turn_player_id=30, event_active="card_trade")
    p = mk_player(30, 1003, "P")
    c = Card(game_id=1003, player_id=30, card_type="detective", description="11", discarded=False)
    db.add_all([game, p, c])
    db.commit()
    db.refresh(c)

    with pytest.raises(Exception) as exc:
        await enviar_carta_logic(
            {
                "game_id": game.game_id,
                "from_player_id": p.player_id,
                "to_player_id": p.player_id,  # mismo jugador
                "card_id": c.card_id,
            },
            db,
        )
    # FastAPI levanta HTTPException con 400
    assert "400" in str(exc.value) or "No puedes enviarte una carta a ti mismo" in str(exc.value)


@pytest.mark.asyncio
async def test_card_trade_choose_player_broadcast_incluye_manos_y_pairs(db, monkeypatch):
    """
    Al elegir jugador en card_trade debe emitirse 'elegir_carta_evento' con:
    - pairs cruzados
    - players_choices con manos y to_player_id
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)

    # Seed
    game = mk_game(1004, turn_player_id=40, event_active=None)
    actor = mk_player(40, 1004, "Actor")
    target = mk_player(41, 1004, "Target")
    ev_trade = Card(
        game_id=1004, player_id=40, card_type="event", description="21", discarded=False
    )
    a_card = Card(
        game_id=1004, player_id=40, card_type="detective", description="11", discarded=False
    )
    t_card = Card(
        game_id=1004, player_id=41, card_type="detective", description="12", discarded=False
    )
    db.add_all([game, actor, target, ev_trade, a_card, t_card])
    db.commit()

    # Jugar + elegir jugador
    await play_card_trade(actor.player_id, game.game_id, ev_trade.card_id, db)
    mock_broadcast.reset_mock()
    await choose_player_event_logic(
        {
            "player_id": actor.player_id,
            "game_id": game.game_id,
            "target_player_id": target.player_id,
            "event_card_id": ev_trade.card_id,
        },
        db,
    )

    # Verificaciones de WS
    assert mock_broadcast.await_count == 1
    payload, chan = mock_broadcast.await_args.args
    assert payload["titulo"] == "elegir_cartas"
    datos = payload["datos"]
    assert datos["event_name"] == "card_trade"
    assert datos["event_card_id"] == ev_trade.card_id
    assert {"from_player_id": actor.player_id, "to_player_id": target.player_id} in datos["pairs"]
    assert {"from_player_id": target.player_id, "to_player_id": actor.player_id} in datos["pairs"]
    pcs = {pc["player_id"]: pc for pc in datos["players_choices"]}
    assert actor.player_id in pcs and target.player_id in pcs
    assert pcs[actor.player_id]["to_player_id"] == target.player_id
    assert pcs[target.player_id]["to_player_id"] == actor.player_id
    # manos incluidas
    assert any(c["card_type"] == "detective" for c in pcs[actor.player_id]["hand"])
    assert any(c["card_type"] == "detective" for c in pcs[target.player_id]["hand"])
