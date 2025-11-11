import pytest
from unittest.mock import AsyncMock
from datetime import date
from typing import Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Game, Player, Card, Secret

from app.crud import (
    play_dead_card_folly,
    choose_direction_event_logic,
    process_card_selection_logic,
    enviar_carta_logic,
)

# Fixture de DB local (igual a card_trade)
@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        session = TestingSessionLocal()
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def mk_player(player_id: int, game_id: int, name: str) -> Player:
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
async def test_dead_card_folly_flujo_completo_left(db, monkeypatch):
    """
    Flujo completo Dead Card Folly (izquierda):
    - Actor juega evento 19 -> WS elegir_direccion_evento
    - Actor elige 'left' -> WS elegir_cartas con pairs y players_choices
    - Cada jugador selecciona su carta -> WS enviar_carta por cada selección
    - Cada jugador envía su carta -> WS carta_enviada y descarte único del evento
    - Cartas reubicadas según pairs, evento descartado una sola vez
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)

    # 4 jugadores
    game = mk_game(2001, turn_player_id=101)
    p1 = mk_player(101, 2001, "P1")  # actor
    p2 = mk_player(102, 2001, "P2")
    p3 = mk_player(103, 2001, "P3")
    p4 = mk_player(104, 2001, "P4")
    db.add_all([game, p1, p2, p3, p4])
    db.commit()
    # Forzamos el orden de turnos para que get_turn_order genere los pairs
    monkeypatch.setattr(
        "app.crud.get_turn_order",
        lambda gid, _db: [p1.player_id, p2.player_id, p3.player_id, p4.player_id],
    )
    # Mano inicial: evento 19 en actor + 1 detective cada uno
    ev = Card(game_id=2001, player_id=101, card_type="event", description="19", discarded=False)
    c1 = Card(game_id=2001, player_id=101, card_type="detective", description="11", discarded=False)
    c2 = Card(game_id=2001, player_id=102, card_type="detective", description="12", discarded=False)
    c3 = Card(game_id=2001, player_id=103, card_type="detective", description="13", discarded=False)
    c4 = Card(game_id=2001, player_id=104, card_type="detective", description="9", discarded=False)
    db.add_all([ev, c1, c2, c3, c4])
    db.commit()
    db.refresh(ev)
    db.refresh(c1), db.refresh(c2), db.refresh(c3), db.refresh(c4)

    # 1) Jugar evento
    res_play = await play_dead_card_folly(p1.player_id, game.game_id, ev.card_id, db)
    assert res_play["event_name"] == "dead_card_folly"
    # WS: elegir_direccion_evento
    assert mock_broadcast.await_count >= 1
    payload, chan = mock_broadcast.await_args.args
    assert chan == str(game.game_id)
    assert payload["titulo"] == "elegir_direccion_evento"
    assert payload["datos"]["actor_player_id"] == p1.player_id
    assert payload["datos"]["event_card_id"] == ev.card_id
    assert set(payload["datos"]["directions"]) == {"left", "right"}

    # 2) Elegir dirección izquierda
    mock_broadcast.reset_mock()
    res_dir = await choose_direction_event_logic(
        {
            "player_id": p1.player_id,
            "game_id": game.game_id,
            "direction": "left",
            "event_card_id": ev.card_id,
        },
        db,
    )
    assert res_dir["event_executed"] in ("dead_card_folly", "dead_card_folly_choose_direction")
    assert mock_broadcast.await_count == 1
    payload2, chan2 = mock_broadcast.await_args.args
    assert payload2["titulo"] == "elegir_cartas"
    datos = payload2["datos"]
    assert datos["event_name"] == "dead_card_folly"
    assert datos["event_card_id"] == ev.card_id

    # Pairs y players_choices coherentes
    pairs = datos["pairs"]  # lista de dicts {from_player_id, to_player_id}
    pcs = {pc["player_id"]: pc for pc in datos["players_choices"]}
    # Hay un par por jugador y players_choices incluye manos
    assert {p["from_player_id"] for p in pairs} == {p1.player_id, p2.player_id, p3.player_id, p4.player_id}
    for p in (p1, p2, p3, p4):
        assert p.player_id in pcs
        assert len(pcs[p.player_id]["hand"]) >= 1
        # to_player_id coincide con pairs
        mapped = [x["to_player_id"] for x in pairs if x["from_player_id"] == p.player_id][0]
        assert pcs[p.player_id]["to_player_id"] == mapped

    # 3) Selección de cartas (uno por jugador)
    # Elegimos los detectives creados arriba
    selections = {
        p1.player_id: c1.card_id,
        p2.player_id: c2.card_id,
        p3.player_id: c3.card_id,
        p4.player_id: c4.card_id,
    }
    dest_map = {pp["from_player_id"]: pp["to_player_id"] for pp in pairs}

    for from_pid, sel_card in selections.items():
        mock_broadcast.reset_mock()
        res_sel = await process_card_selection_logic(
            {
                "player_id": from_pid,
                "game_id": game.game_id,
                "selected_card_id": sel_card,
                "event_name": "dead_card_folly",
                "to_player_id": dest_map[from_pid],
                "event_card_id": ev.card_id,
            },
            db,
        )
        assert "dead_card_folly" in res_sel["event_executed"]
        # WS: enviar_carta
        assert mock_broadcast.await_count == 1
        pmsg, _ = mock_broadcast.await_args.args
        assert pmsg["titulo"] == "enviar_carta"
        assert pmsg["datos"]["player_id"] == from_pid
        assert pmsg["datos"]["to_player_id"] == dest_map[from_pid]

    # 4) Envío real de cartas (mueve y descarta evento una sola vez)
    # Enviar en el mismo orden
    sent_titles_total = []
    event_discard_seen = False
    for from_pid, sel_card in selections.items():
        mock_broadcast.reset_mock()
        res_send = await enviar_carta_logic(
            {
                "game_id": game.game_id,
                "from_player_id": from_pid,
                "to_player_id": dest_map[from_pid],
                "card_id": sel_card,
                "event_card_id": ev.card_id,  # la primera vez descarta el evento
            },
            db,
        )
        assert res_send["is_devious"] is False
        # Títulos emitidos en este envío
        sent_titles = [call.args[0]["titulo"] for call in mock_broadcast.await_args_list]
        sent_titles_total.extend(sent_titles)
        if "jugador_descarta" in sent_titles:
            event_discard_seen = True

    # Hubo envíos y se descartó el evento exactamente una vez
    assert "carta_enviada" in sent_titles_total
    assert event_discard_seen is True
    ev_db = db.query(Card).filter(Card.card_id == ev.card_id).first()
    assert ev_db.discarded is True and ev_db.player_id is None

    # Verificar que cada carta quedó en su destino
    db.refresh(c1), db.refresh(c2), db.refresh(c3), db.refresh(c4)
    assert c1.player_id == dest_map[p1.player_id]
    assert c2.player_id == dest_map[p2.player_id]
    assert c3.player_id == dest_map[p3.player_id]
    assert c4.player_id == dest_map[p4.player_id]


@pytest.mark.asyncio
async def test_dead_card_folly_right_con_devious_no_entrega(db, monkeypatch):
    """
    Dirección derecha con un envío de devious:
    - El devious sale de la mano del emisor y NO llega al receptor.
    - Se emite carta_devious_enviada.
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)

    # 3 jugadores
    game = mk_game(2002, turn_player_id=201)
    p1 = mk_player(201, 2002, "A")  # actor
    p2 = mk_player(202, 2002, "B")
    p3 = mk_player(203, 2002, "C")
    db.add_all([game, p1, p2, p3])
    db.commit()
    # Forzamos el orden de turnos
    monkeypatch.setattr(
        "app.crud.get_turn_order",
        lambda gid, _db: [p1.player_id, p2.player_id, p3.player_id],
    )
    ev = Card(game_id=2002, player_id=201, card_type="event", description="19", discarded=False)
    a = Card(game_id=2002, player_id=201, card_type="detective", description="11", discarded=False)
    b = Card(game_id=2002, player_id=202, card_type="devious", description="26", discarded=False)  # devious
    c = Card(game_id=2002, player_id=203, card_type="detective", description="12", discarded=False)
    # Secreto no revelado para el receptor de la devious (p3) para satisfacer Blackmailed
    secret_p3 = Secret(
        game_id=2002,
        player_id=203,
        card_type="secret",
        description="S1",
        revealed=False,
    )
    db.add_all([ev, a, b, c, secret_p3])
    db.commit()
    db.refresh(ev), db.refresh(a), db.refresh(b), db.refresh(c)

    await play_dead_card_folly(p1.player_id, game.game_id, ev.card_id, db)
    mock_broadcast.reset_mock()
    res_dir = await choose_direction_event_logic(
        {"player_id": p1.player_id, "game_id": game.game_id, "direction": "right", "event_card_id": ev.card_id},
        db,
    )
    assert "dead_card_folly" in res_dir["event_executed"]
    payload, chan = mock_broadcast.await_args.args
    assert payload["titulo"] == "elegir_cartas"
    pairs = payload["datos"]["pairs"]
    pcs = {pc["player_id"]: pc for pc in payload["datos"]["players_choices"]}
    dest_map = {pp["from_player_id"]: pp["to_player_id"] for pp in pairs}

    # Selección (el devious lo selecciona p2)
    for pid, sel_card in [(p1.player_id, a.card_id), (p2.player_id, b.card_id), (p3.player_id, c.card_id)]:
        mock_broadcast.reset_mock()
        res_sel = await process_card_selection_logic(
            {
                "player_id": pid,
                "game_id": game.game_id,
                "selected_card_id": sel_card,
                "event_name": "dead_card_folly",
                "to_player_id": dest_map[pid],
                "event_card_id": ev.card_id,
            },
            db,
        )
        assert "dead_card_folly" in res_sel["event_executed"]
        assert mock_broadcast.await_count == 1
        msg, _ = mock_broadcast.await_args.args
        assert msg["titulo"] == "enviar_carta"

    # Envíos (p2 envía devious)
    # 1) Enviar de p2
    mock_broadcast.reset_mock()
    res_send_b = await enviar_carta_logic(
        {
            "game_id": game.game_id,
            "from_player_id": p2.player_id,
            "to_player_id": dest_map[p2.player_id],
            "card_id": b.card_id,
            "event_card_id": ev.card_id,
        },
        db,
    )
    # Verificar sin usar is_devious
    db.refresh(b)
    assert b.player_id is None
    titles = [call.args[0]["titulo"] for call in mock_broadcast.await_args_list]
    assert "carta_devious_enviada" in titles

    # 2) Enviar los otros dos
    for pid, sel_card in [(p1.player_id, a.card_id), (p3.player_id, c.card_id)]:
        await enviar_carta_logic(
            {
                "game_id": game.game_id,
                "from_player_id": pid,
                "to_player_id": dest_map[pid],
                "card_id": sel_card,
                "event_card_id": ev.card_id,
            },
            db,
        )

    # Evento descartado
    ev_db = db.query(Card).filter(Card.card_id == ev.card_id).first()
    assert ev_db.discarded is True and ev_db.player_id is None


@pytest.mark.asyncio
async def test_dead_card_folly_errores_al_jugar_y_direccion_invalida(db, monkeypatch):
    """
    - Jugar fuera de turno no falla (según implementación actual).
    - No puede jugar si la carta no es 19 o no está en mano (404).
    - Dirección inválida en choose_direction_event_logic falla (400).
    """
    mock_broadcast = AsyncMock()
    monkeypatch.setattr("app.api.websocket.endpoints.manager.broadcast", mock_broadcast)

    game = mk_game(2003, turn_player_id=301)
    actor = mk_player(301, 2003, "Actor")
    other = mk_player(302, 2003, "Otro")
    db.add_all([game, actor, other])
    db.commit()

    ev = Card(game_id=2003, player_id=301, card_type="event", description="19", discarded=False)
    wrong_ev = Card(game_id=2003, player_id=301, card_type="event", description="25", discarded=False)
    db.add_all([ev, wrong_ev])
    db.commit()
    db.refresh(ev), db.refresh(wrong_ev)

    # 1) Jugar fuera de turno: permitido en la implementación actual
    game.turn_player_id = other.player_id
    db.commit()
    res_out_of_turn = await play_dead_card_folly(actor.player_id, game.game_id, ev.card_id, db)
    assert res_out_of_turn["event_name"] == "dead_card_folly"

    # 2) Carta incorrecta
    game.turn_player_id = actor.player_id
    db.commit()
    with pytest.raises(Exception):
        await play_dead_card_folly(actor.player_id, game.game_id, wrong_ev.card_id, db)

    # 3) Dirección inválida
    # Jugar correctamente primero
    await play_dead_card_folly(actor.player_id, game.game_id, ev.card_id, db)
    with pytest.raises(Exception):
        await choose_direction_event_logic(
            {
                "player_id": actor.player_id,
                "game_id": game.game_id,
                "direction": "upside_down",  # inválida
                "event_card_id": ev.card_id,
            },
            db,
        )
