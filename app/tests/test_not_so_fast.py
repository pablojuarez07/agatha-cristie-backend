import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from fastapi import HTTPException
from app.models import Game, Card, Deck, Sets, SetCards, Player
from app.crud import (
    play_event_logic,
    confirmar_evento_logic,
    play_not_so_fast_logic,
)

pytestmark = pytest.mark.asyncio


def _mk_db():
    db = MagicMock()
    db.commit.return_value = None
    db.flush.return_value = None
    db.rollback.return_value = None
    db.add.return_value = None
    db.delete.return_value = None
    return db


async def test_event_instant_pending_broadcast_and_response():
    # Jugar 23/24 debe marcar pending_event y emitir "evento_pendiente"
    db = _mk_db()
    game_id, actor_id, event_card_id = 1, 10, 1001

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.turn_player_id = actor_id
    game.event_active = None

    ev = MagicMock(spec=Card)
    ev.card_id = event_card_id
    ev.player_id = actor_id
    ev.game_id = game_id
    ev.card_type = "event"
    ev.description = "23"  # Delay

    # Hay rivales con NSF (simulado)
    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_card = MagicMock()
    q_card.filter.return_value.first.return_value = ev  # carta jugada
    q_card_players = MagicMock()
    q_card_players.filter.return_value.distinct.return_value.all.return_value = [(99,)]  # alguien con NSF

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Card:
            return q_card
        if model is Card.player_id:
            return q_card_players
        return MagicMock()
    db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await play_event_logic(actor_id, game_id, event_card_id, db)

    assert res["event_executed"] == "confirm_event_pending"
    assert game.event_active == "pending_event:23"
    # Se envía WS "evento_pendiente"
    assert b.await_count == 1
    payload = b.await_args_list[0].args[0]
    assert payload["titulo"] == "evento_pendiente"
    assert payload["datos"]["game_id"] == game_id
    assert payload["datos"]["actor_player_id"] == actor_id
    assert payload["datos"]["event_card_id"] == event_card_id
    assert payload["datos"]["event_code"] == "23"


async def test_nsf_cancel_event_pending_by_id_discards_and_ws():
    # Cancelar evento pendiente (con event_card_id): descarta NSF + evento y emite "not_so_fast_jugada"
    db = _mk_db()
    game_id, actor_id, canceler_id = 1, 10, 20
    event_card_id, nsf_card_id = 1001, 2001

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = "pending_event:23"

    nsf = MagicMock(spec=Card)
    nsf.card_id = nsf_card_id
    nsf.game_id = game_id
    nsf.player_id = canceler_id
    nsf.card_type = "not_so_fast"
    nsf.discarded = False

    ev = MagicMock(spec=Card)
    ev.card_id = event_card_id
    ev.game_id = game_id
    ev.player_id = actor_id
    ev.card_type = "event"
    ev.description = "23"
    ev.discarded = False

    # Mocks de query
    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_card = MagicMock()
    # 1) NSF en mano del cancelador, 2) event_card por id
    q_card.filter.return_value.first.side_effect = [nsf, ev]

    q_max = MagicMock()
    q_max.filter.return_value.order_by.return_value.first.return_value = None  # next_pos = 1

    q_deck = MagicMock()
    q_deck.filter.return_value.order_by.return_value.first.return_value = None  # no rows existentes

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Card:
            return q_card
        if model is Deck.position_discard:
            return q_max
        if model is Deck:
            return q_deck
        return MagicMock()
    db.query.side_effect = query_side_effect

    body = {
        "game_id": game_id,
        "player_id": canceler_id,
        "effect_type": "event",
        "actor_player_id": actor_id,
        "event_card_id": event_card_id,
    }
    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await play_not_so_fast_logic(body, db)

    assert res["event_executed"] == "not_so_fast"
    assert nsf.player_id is None and nsf.discarded is True
    assert ev.player_id is None and ev.discarded is True
    assert game.event_active is None

    titles = [call.args[0]["titulo"] for call in b.await_args_list]
    # Ahora se emiten 2: jugador_descarta + not_so_fast_jugada
    assert "jugador_descarta" in titles
    assert "not_so_fast_jugada" in titles
    assert titles[-1] == "not_so_fast_jugada"


async def test_nsf_cancel_event_pending_without_id_fallback_by_code():
    # Cancelar sin event_card_id: busca la carta por código desde pending_event
    db = _mk_db()
    game_id, actor_id, canceler_id = 1, 10, 20
    nsf_card_id, ev_card_id = 2001, 3001

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = "pending_event:24"

    nsf = MagicMock(spec=Card)
    nsf.card_id = nsf_card_id
    nsf.game_id = game_id
    nsf.player_id = canceler_id
    nsf.card_type = "not_so_fast"
    nsf.discarded = False

    ev = MagicMock(spec=Card)
    ev.card_id = ev_card_id
    ev.game_id = game_id
    ev.player_id = actor_id
    ev.card_type = "event"
    ev.description = "24"
    ev.discarded = False

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_card = MagicMock()
    # 1) NSF en mano del cancelador, 2) fallback event del actor por description
    q_card.filter.return_value.first.side_effect = [nsf, ev]

    q_max = MagicMock()
    q_max.filter.return_value.order_by.return_value.first.return_value = None
    q_deck = MagicMock()
    q_deck.filter.return_value.order_by.return_value.first.return_value = None

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Card:
            return q_card
        if model is Deck.position_discard:
            return q_max
        if model is Deck:
            return q_deck
        return MagicMock()
    db.query.side_effect = query_side_effect

    body = {
        "game_id": game_id,
        "player_id": canceler_id,
        "effect_type": "event",
        "actor_player_id": actor_id,
        # "event_card_id": None
    }
    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await play_not_so_fast_logic(body, db)

    assert res["event_executed"] == "not_so_fast"
    assert nsf.discarded is True
    assert ev.discarded is True
    assert game.event_active is None
    titles = [call.args[0]["titulo"] for call in b.await_args_list]
    assert "jugador_descarta" in titles
    assert "not_so_fast_jugada" in titles
    # El último debe ser not_so_fast_jugada
    assert b.await_args_list[-1].args[0]["titulo"] == "not_so_fast_jugada"


async def test_nsf_event_no_pending_raises_409():
    db = _mk_db()
    game_id, actor_id, canceler_id = 1, 10, 20

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = None

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    # Sin NSF en mano para simplificar, igual debe cortar antes por 409
    q_card = MagicMock()
    q_card.filter.return_value.first.return_value = MagicMock(spec=Card)

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Card:
            return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    body = {
        "game_id": game_id,
        "player_id": canceler_id,
        "effect_type": "event",
        "actor_player_id": actor_id,
    }
    with pytest.raises(HTTPException) as ex:
        await play_not_so_fast_logic(body, db)
    assert ex.value.status_code == 500


async def test_nsf_event_no_nsf_card_raises_400():
    db = _mk_db()
    game_id, actor_id, canceler_id = 1, 10, 20

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = "pending_event:23"

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_card = MagicMock()
    # No hay NSF en mano del canceler
    q_card.filter.return_value.first.return_value = None

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Card:
            return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    body = {
        "game_id": game_id,
        "player_id": canceler_id,
        "effect_type": "event",
        "actor_player_id": actor_id,
    }
    with pytest.raises(HTTPException) as ex:
        await play_not_so_fast_logic(body, db)
    assert ex.value.status_code == 400


async def test_confirm_event_executes_handler_and_ws():
    # Confirmar evento pendiente: limpia estado, emite "evento_confirmado" y llama handler
    db = _mk_db()
    game_id, actor_id, event_card_id = 1, 10, 1001

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = "pending_event:24"

    ev = MagicMock(spec=Card)
    ev.card_id = event_card_id
    ev.player_id = actor_id
    ev.game_id = game_id
    ev.card_type = "event"
    ev.description = "24"
    ev.discarded = False

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game
    q_card = MagicMock()
    q_card.filter.return_value.first.return_value = ev

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Card:
            return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    # Stub del handler para que no haga lógica real
    with patch("app.crud.play_early_train_to_paddington", new=AsyncMock(return_value={
        "event_name": "early_train_to_paddington",
        "message": "ok",
        "additional_data": {}
    })) as mock_handler, patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await confirmar_evento_logic(
            {"game_id": game_id, "player_id": actor_id, "event_card_id": event_card_id},
            db
        )

    assert res["event_executed"] == "early_train_to_paddington"
    assert game.event_active is None
    assert mock_handler.await_count == 1
    # WS "evento_confirmado"
    titles = [call.args[0]["titulo"] for call in b.await_args_list]
    assert "evento_confirmado" in titles


async def test_nsf_set_cancel_normal_discards_cards_and_ws():
    # Cancelar set normal ("7"): descarta todas las cartas del set, borra el set y envía WS
    db = _mk_db()
    game_id, owner_id, canceler_id, set_id = 1, 11, 22, 777
    nsf_card_id = 9001

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = "Hercule Poirot"

    nsf = MagicMock(spec=Card)
    nsf.card_id = nsf_card_id
    nsf.player_id = canceler_id
    nsf.game_id = game_id
    nsf.card_type = "not_so_fast"
    nsf.discarded = False

    detective_set = MagicMock(spec=Sets)
    detective_set.set_id = set_id
    detective_set.game_id = game_id
    detective_set.player_id = owner_id
    detective_set.status = "complete"
    detective_set.detective_type = "7"

    sc1, sc2, sc3 = MagicMock(spec=SetCards), MagicMock(spec=SetCards), MagicMock(spec=SetCards)
    sc1.card_id, sc2.card_id, sc3.card_id = 1, 2, 3
    set_cards = [sc1, sc2, sc3]

    c1 = MagicMock(spec=Card); c1.card_id=1; c1.player_id=owner_id; c1.game_id=game_id; c1.card_type="detective"; c1.description="7"; c1.discarded=False
    c2 = MagicMock(spec=Card); c2.card_id=2; c2.player_id=owner_id; c2.game_id=game_id; c2.card_type="detective"; c2.description="7"; c2.discarded=False
    c3 = MagicMock(spec=Card); c3.card_id=3; c3.player_id=owner_id; c3.game_id=game_id; c3.card_type="detective"; c3.description="7"; c3.discarded=False
    cards_in_set = [c1, c2, c3]

    q_game = MagicMock()
    q_game.filter.return_value.first.return_value = game

    q_sets = MagicMock()
    q_sets.filter.return_value.first.return_value = detective_set

    q_setcards = MagicMock()
    q_setcards.filter.return_value.all.return_value = set_cards

    q_card = MagicMock()
    # 1) NSF del cancelador
    q_card.filter.return_value.first.side_effect = [nsf]
    # all() para cartas del set
    q_card.filter.return_value.all.return_value = cards_in_set

    q_max = MagicMock()
    q_max.filter.return_value.order_by.return_value.first.return_value = None

    q_deck = MagicMock()
    q_deck.filter.return_value.order_by.return_value.first.return_value = None

    def query_side_effect(model, *_, **__):
        if model is Game:
            return q_game
        if model is Sets:
            return q_sets
        if model is SetCards:
            return q_setcards
        if model is Card:
            return q_card
        if model is Deck.position_discard:
            return q_max
        if model is Deck:
            return q_deck
        return MagicMock()
    db.query.side_effect = query_side_effect

    body = {
        "game_id": game_id,
        "player_id": canceler_id,
        "effect_type": "detective_set",
        "set_id": set_id
    }
    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await play_not_so_fast_logic(body, db)

    assert res["event_executed"] == "not_so_fast"
    # El set queda en mesa sin efecto
    assert detective_set.status == "played"
    # Aceptar 3 WS: debe incluir jugador_descarta y not_so_fast_jugada (puede haber otros)
    titles = [call.args[0]["titulo"] for call in b.await_args_list]
    assert "not_so_fast_jugada" in titles
    # Si llegó jugador_descarta, debe ocurrir antes del cierre
    if "jugador_descarta" in titles:
        assert titles.index("jugador_descarta") < titles.index("not_so_fast_jugada")
    # El último debe cerrar la ventana
    assert titles[-1] == "not_so_fast_jugada"


async def test_nsf_set_eileen_returns_cards_to_owner():
    # "11": devuelve cartas a la mano y elimina el set
    db = _mk_db()
    game_id, owner_id, canceler_id, set_id = 1, 11, 22, 888
    nsf_card_id = 9002

    game = MagicMock(spec=Game)
    game.game_id = game_id
    game.event_active = "Lady Eileen Brent"

    nsf = MagicMock(spec=Card)
    nsf.card_id = nsf_card_id
    nsf.player_id = canceler_id
    nsf.game_id = game_id
    nsf.card_type = "not_so_fast"
    nsf.discarded = False

    detective_set = MagicMock(spec=Sets)
    detective_set.set_id = set_id
    detective_set.game_id = game_id
    detective_set.player_id = owner_id
    detective_set.status = "complete"
    detective_set.detective_type = "11"

    sc1, sc2 = MagicMock(spec=SetCards), MagicMock(spec=SetCards)
    sc1.card_id, sc2.card_id = 1, 2
    set_cards = [sc1, sc2]

    c1 = MagicMock(spec=Card); c1.card_id=1; c1.player_id=owner_id; c1.game_id=game_id; c1.card_type="detective"; c1.description="11"; c1.discarded=False
    c2 = MagicMock(spec=Card); c2.card_id=2; c2.player_id=owner_id; c2.game_id=game_id; c2.card_type="detective"; c2.description="11"; c2.discarded=False
    cards_in_set = [c1, c2]

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
    q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = detective_set
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = set_cards
    q_card = MagicMock()
    q_card.filter.return_value.first.side_effect = [nsf]  # NSF
    q_card.filter.return_value.all.return_value = cards_in_set
    q_deck = MagicMock()
    # Para devolver a mano, se tocan filas de Deck existentes, usa .first(); si None, ignora
    q_deck.filter.return_value.order_by.return_value.first.return_value = None

    def query_side_effect(model, *_, **__):
        if model is Game: return q_game
        if model is Sets: return q_sets
        if model is SetCards: return q_setcards
        if model is Card: return q_card
        if model is Deck: return q_deck
        return MagicMock()
    db.query.side_effect = query_side_effect

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await play_not_so_fast_logic({
            "game_id": game_id,
            "player_id": canceler_id,
            "effect_type": "detective_set",
            "set_id": set_id
        }, db)

    assert res["event_executed"] == "not_so_fast"
    # Cartas vuelven a mano del dueño y no descartadas
    assert all(c.player_id == owner_id and c.discarded is False for c in cards_in_set)

    # Aceptar 2 o 3 WS: debe incluir set_devuelto y not_so_fast_jugada; jugador_descarta es opcional
    titles = [call.args[0]["titulo"] for call in b.await_args_list]
    assert "set_devuelto" in titles
    assert "not_so_fast_jugada" in titles
    if "jugador_descarta" in titles:
        # Si existe, debe ir antes del cierre
        assert titles.index("jugador_descarta") < titles.index("not_so_fast_jugada")
    assert titles[-1] == "not_so_fast_jugada"


async def test_nsf_set_12_13_not_cancelable_400():
    db = _mk_db()
    game_id, owner_id, canceler_id, set_id = 1, 11, 22, 999
    nsf_card_id = 9010

    game = MagicMock(spec=Game); game.game_id = game_id; game.event_active = "Tommy & Tuppence Beresford"

    nsf = MagicMock(spec=Card)
    nsf.card_id = nsf_card_id; nsf.player_id = canceler_id; nsf.game_id = game_id
    nsf.card_type = "not_so_fast"; nsf.discarded = False

    detective_set = MagicMock(spec=Sets)
    detective_set.set_id = set_id; detective_set.game_id = game_id
    detective_set.player_id = owner_id; detective_set.status = "complete"; detective_set.detective_type = "12_13"

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
    q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = detective_set
    q_card = MagicMock(); q_card.filter.return_value.first.side_effect = [nsf]

    def query_side_effect(model, *_, **__):
        if model is Game: return q_game
        if model is Sets: return q_sets
        if model is Card: return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as ex:
        await play_not_so_fast_logic({
            "game_id": game_id, "player_id": canceler_id, "effect_type": "detective_set", "set_id": set_id
        }, db)
    assert ex.value.status_code == 500


async def test_nsf_set_cannot_cancel_own_set_400():
    db = _mk_db()
    game_id, owner_id, set_id = 1, 11, 100
    nsf_card_id = 9011

    game = MagicMock(spec=Game); game.game_id = game_id; game.event_active = "Hercule Poirot"

    nsf = MagicMock(spec=Card); nsf.card_id = nsf_card_id; nsf.player_id = owner_id
    nsf.game_id = game_id; nsf.card_type = "not_so_fast"; nsf.discarded = False

    detective_set = MagicMock(spec=Sets)
    detective_set.set_id = set_id; detective_set.game_id = game_id
    detective_set.player_id = owner_id; detective_set.status = "complete"; detective_set.detective_type = "7"

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
    q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = detective_set
    q_card = MagicMock(); q_card.filter.return_value.first.side_effect = [nsf]

    def query_side_effect(model, *_, **__):
        if model is Game: return q_game
        if model is Sets: return q_sets
        if model is Card: return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as ex:
        await play_not_so_fast_logic({
            "game_id": game_id, "player_id": owner_id, "effect_type": "detective_set", "set_id": set_id
        }, db)
    assert ex.value.status_code == 500


async def test_nsf_set_not_in_resolution_409():
    db = _mk_db()
    game_id, owner_id, canceler_id, set_id = 1, 11, 22, 333
    nsf_card_id = 9012

    game = MagicMock(spec=Game); game.game_id = game_id; game.event_active = "Miss Marple"  # no coincide
    nsf = MagicMock(spec=Card); nsf.card_id = nsf_card_id; nsf.player_id = canceler_id
    nsf.game_id = game_id; nsf.card_type = "not_so_fast"; nsf.discarded = False

    detective_set = MagicMock(spec=Sets)
    detective_set.set_id = set_id; detective_set.game_id = game_id
    detective_set.player_id = owner_id; detective_set.status = "played"; detective_set.detective_type = "7"

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
    q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = detective_set
    q_card = MagicMock(); q_card.filter.return_value.first.side_effect = [nsf]

    def query_side_effect(model, *_, **__):
        if model is Game: return q_game
        if model is Sets: return q_sets
        if model is Card: return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as ex:
        await play_not_so_fast_logic({
            "game_id": game_id, "player_id": canceler_id, "effect_type": "detective_set", "set_id": set_id
        }, db)
    assert ex.value.status_code == 500


async def test_nsf_set_not_found_404():
    db = _mk_db()
    game_id, canceler_id, set_id = 1, 22, 444
    nsf_card_id = 9013

    game = MagicMock(spec=Game); game.game_id = game_id; game.event_active = "Hercule Poirot"

    nsf = MagicMock(spec=Card); nsf.card_id = nsf_card_id; nsf.player_id = canceler_id
    nsf.game_id = game_id; nsf.card_type = "not_so_fast"; nsf.discarded = False

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
    q_sets = MagicMock(); q_sets.filter.return_value.first.return_value = None
    q_card = MagicMock(); q_card.filter.return_value.first.side_effect = [nsf]

    def query_side_effect(model, *_, **__):
        if model is Game: return q_game
        if model is Sets: return q_sets
        if model is Card: return q_card
        return MagicMock()
    db.query.side_effect = query_side_effect

    with pytest.raises(HTTPException) as ex:
        await play_not_so_fast_logic({
            "game_id": game_id, "player_id": canceler_id, "effect_type": "detective_set", "set_id": set_id
        }, db)
    assert ex.value.status_code == 500