import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from fastapi import HTTPException
from app.crud import choose_set_event_logic


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.query = MagicMock()
    db.add = MagicMock()
    db.flush = MagicMock()
    db.commit = MagicMock()
    db.rollback = MagicMock()
    return db


@pytest.mark.asyncio
async def test_add_card_to_set_success_elegir_secreto(mock_db):
    """
    Agregar un detective normal (Poirot '7') a un set propio '7' debe:
    - actualizar el set (set_actualizado)
    - emitir elegir_secreto_set
    - devolver detective_set_extended
    """
    choose_data = {
        "player_id": 1,
        "game_id": 1,
        "set_id": 101,
        "card_id": 201,
        "event_type": "add_card_to_set",
    }

    # Mocks de entidades
    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="7")
    mock_card = MagicMock(card_id=201, player_id=1, game_id=1, card_type="detective", description="7", discarded=False)
    mock_deck_row = MagicMock()
    sc1 = MagicMock(card_id=201)
    card_in_set = MagicMock(card_id=201, description="7", card_type="detective")
    secret1 = MagicMock(secret_id=501, description="S1", player_id=2, revealed=False)

    # Orden de queries en choose_set_event_logic (rama add_card_to_set con elegir_secreto_set):
    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = mock_deck_row
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1]
    q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [card_in_set]
    q_secrets = MagicMock(); q_secrets.filter.return_value.all.return_value = [secret1]
    q_remaining = MagicMock(); q_remaining.filter.return_value.all.return_value = []

    mock_db.query.side_effect = [q_game, q_set, q_card, q_deck, q_setcards, q_cards, q_secrets, q_remaining]

    with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
         patch('app.crud.jsonable_encoder', side_effect=lambda x: x):
        result = await choose_set_event_logic(choose_data, mock_db)

    # Resultado
    assert result["event_executed"] == "detective_set_extended"
    # 2 broadcasts: set_actualizado y luego elegir_secreto_set
    assert mock_broadcast.await_count == 2
    first_call_args = mock_broadcast.await_args_list[0].args[0]
    second_call_args = mock_broadcast.await_args_list[1].args[0]
    assert first_call_args["titulo"] == "set_actualizado"
    assert second_call_args["titulo"] == "elegir_secreto_set"


@pytest.mark.asyncio
async def test_add_card_to_set_success_elegir_jugador(mock_db):
    """
    Agregar un detective normal (Bundle '11') a un set propio '11' debe:
    - actualizar el set (set_actualizado)
    - emitir elegir_jugador_set
    """
    choose_data = {
        "player_id": 1,
        "game_id": 1,
        "set_id": 101,
        "card_id": 202,
        "event_type": "add_card_to_set",
    }

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="11")
    mock_card = MagicMock(card_id=202, player_id=1, game_id=1, card_type="detective", description="11", discarded=False)
    mock_deck_row = MagicMock()
    sc1 = MagicMock(card_id=202)
    card_in_set = MagicMock(card_id=202, description="11", card_type="detective")
    p2 = MagicMock(player_id=2, name="Jugador 2")
    p3 = MagicMock(player_id=3, name="Jugador 3")

    # Orden de queries:
    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = mock_deck_row
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1]
    q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [card_in_set]
    q_players = MagicMock(); q_players.filter.return_value.all.return_value = [p2, p3]
    q_remaining = MagicMock(); q_remaining.filter.return_value.all.return_value = []

    mock_db.query.side_effect = [q_game, q_set, q_card, q_deck, q_setcards, q_cards, q_players, q_remaining]

    with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
         patch('app.crud.jsonable_encoder', side_effect=lambda x: x):
        result = await choose_set_event_logic(choose_data, mock_db)

    assert result["event_executed"] == "detective_set_extended"
    assert mock_broadcast.await_count == 2
    second_call_args = mock_broadcast.await_args_list[1].args[0]
    assert second_call_args["titulo"] == "elegir_jugador_set"


@pytest.mark.asyncio
async def test_add_card_to_set_success_ariadne(mock_db):
    """
    Agregar Ariadne ('15') a un set de otro jugador debe:
    - actualizar el set (set_actualizado)
    - emitir elegir_secreto_set con action_name 'elegir_secreto_ariadne'
    """
    choose_data = {
        "player_id": 1,
        "game_id": 1,
        "set_id": 101,
        "card_id": 203,
        "event_type": "add_card_to_set",
    }

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=2, status="played", detective_type="11")
    mock_card = MagicMock(card_id=203, player_id=1, game_id=1, card_type="detective", description="15", discarded=False)
    mock_deck_row = MagicMock()
    sc1 = MagicMock(card_id=203)
    card_in_set = MagicMock(card_id=203, description="15", card_type="detective")
    s1 = MagicMock(secret_id=601, description="Sx", player_id=2, revealed=False)

    # Orden de queries:
    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = mock_deck_row
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1]
    q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [card_in_set]
    q_secrets = MagicMock(); q_secrets.filter.return_value.all.return_value = [s1]
    q_remaining = MagicMock(); q_remaining.filter.return_value.all.return_value = []

    mock_db.query.side_effect = [q_game, q_set, q_card, q_deck, q_setcards, q_cards, q_secrets, q_remaining]

    with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
         patch('app.crud.jsonable_encoder', side_effect=lambda x: x):
        result = await choose_set_event_logic(choose_data, mock_db)

    assert result["event_executed"] == "detective_set_extended"
    assert mock_broadcast.await_count == 2
    second_call_args = mock_broadcast.await_args_list[1].args[0]
    assert second_call_args["titulo"] == "elegir_secreto_set"
    assert second_call_args["datos"]["action_name"] == "elegir_secreto_ariadne"
    assert second_call_args["datos"]["set_name"] == "Ariadne Oliver"
    assert second_call_args["datos"]["target_player_id"] == 2


@pytest.mark.asyncio
async def test_add_card_to_set_error_not_your_turn(mock_db):
    choose_data = {
        "player_id": 1,
        "game_id": 1,
        "set_id": 101,
        "card_id": 204,
        "event_type": "add_card_to_set",
    }

    mock_game = MagicMock(game_id=1, turn_player_id=2)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    mock_db.query.side_effect = [q_game]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 400
    assert "No es tu turno" in exc_info.value.detail


@pytest.mark.asyncio
async def test_add_card_to_set_error_wrong_owner_for_normal(mock_db):
    """
    Agregar detective normal a set de otro jugador debe fallar.
    """
    choose_data = {
        "player_id": 1,
        "game_id": 1,
        "set_id": 101,
        "card_id": 205,
        "event_type": "add_card_to_set",
    }

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=2, status="played", detective_type="7")
    mock_card = MagicMock(card_id=205, player_id=1, game_id=1, card_type="detective", description="7", discarded=False)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card

    mock_db.query.side_effect = [q_game, q_set, q_card]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 400
    assert "Solo puedes extender tus propios sets" in exc_info.value.detail


@pytest.mark.asyncio
async def test_add_card_to_set_fails_harley_quin(mock_db):
    """Harley Quin ('14') NO puede agregarse a un set existente (propio) => 400."""

    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 206, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="7")
    mock_card = MagicMock(card_id=206, player_id=1, game_id=1, card_type="detective", description="14", discarded=False)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card

    # Solo hace falta mockear hasta la validación de Harley Quin
    mock_db.query.side_effect = [q_game, q_set, q_card]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 400
    assert "Harley Quin" in exc_info.value.detail

@pytest.mark.asyncio
async def test_add_card_to_set_error_harley_quin_foreign_set(mock_db):
    """Harley Quin ('14') en set ajeno debe fallar (400)."""
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 306, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=2, status="played", detective_type="11")
    mock_card = MagicMock(card_id=306, player_id=1, game_id=1, card_type="detective", description="14", discarded=False)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card

    mock_db.query.side_effect = [q_game, q_set, q_card]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 400
    assert "Harley Quin" in exc_info.value.detail


@pytest.mark.asyncio
async def test_add_card_to_set_error_mismatch_detective(mock_db):
    """Detective no coincide con el set (propio) => 400"""
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 207, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="8")
    mock_card = MagicMock(card_id=207, player_id=1, game_id=1, card_type="detective", description="7", discarded=False)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    mock_db.query.side_effect = [q_game, q_set, q_card]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 400
    assert "no coincide" in exc_info.value.detail

@pytest.mark.asyncio
async def test_add_card_to_set_success_ariadne_own_set(mock_db):
    """
    Nuevo comportamiento: Ariadne ('15') puede agregarse también a un set propio.
    Debe:
    - actualizar el set
    - emitir elegir_secreto_set con action_name 'elegir_secreto_ariadne'
    - target_player_id == owner del set (mismo jugador)
    """
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 208, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="11")
    mock_card = MagicMock(card_id=208, player_id=1, game_id=1, card_type="detective", description="15", discarded=False)
    mock_deck_row = MagicMock()
    sc1 = MagicMock(card_id=208)
    card_in_set = MagicMock(card_id=208, description="15", card_type="detective")
    s1 = MagicMock(secret_id=801, description="S1", player_id=1, revealed=False)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = mock_deck_row
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1]
    q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [card_in_set]
    q_secrets = MagicMock(); q_secrets.filter.return_value.all.return_value = [s1]
    q_remaining = MagicMock(); q_remaining.filter.return_value.all.return_value = []

    mock_db.query.side_effect = [q_game, q_set, q_card, q_deck, q_setcards, q_cards, q_secrets, q_remaining]

    with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
         patch('app.crud.jsonable_encoder', side_effect=lambda x: x):
        res = await choose_set_event_logic(choose_data, mock_db)

    assert res["event_executed"] == "detective_set_extended"
    assert mock_broadcast.await_count == 2
    second = mock_broadcast.await_args_list[1].args[0]
    assert second["titulo"] == "elegir_secreto_set"
    assert second["datos"]["action_name"] == "elegir_secreto_ariadne"
    assert second["datos"]["target_player_id"] == 1



@pytest.mark.asyncio
async def test_add_card_to_set_success_beresford_pair(mock_db):
    """Pares 12/13: carta '13' puede extender set '12' (propio) => elegir_jugador_set"""
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 209, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="12")
    mock_card = MagicMock(card_id=209, player_id=1, game_id=1, card_type="detective", description="13", discarded=False)
    mock_deck_row = MagicMock()
    sc1 = MagicMock(card_id=209)
    card_in_set = MagicMock(card_id=209, description="13", card_type="detective")
    p2 = MagicMock(player_id=2, name="J2")

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = mock_deck_row
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1]
    q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [card_in_set]
    q_players = MagicMock(); q_players.filter.return_value.all.return_value = [p2]
    q_remaining = MagicMock(); q_remaining.filter.return_value.all.return_value = []

    mock_db.query.side_effect = [q_game, q_set, q_card, q_deck, q_setcards, q_cards, q_players, q_remaining]

    with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
         patch('app.crud.jsonable_encoder', side_effect=lambda x: x):
        res = await choose_set_event_logic(choose_data, mock_db)

    assert res["event_executed"] == "detective_set_extended"
    assert mock_broadcast.await_count == 2
    assert mock_broadcast.await_args_list[1].args[0]["titulo"] == "elegir_jugador_set"
    # La carta debe salir de la mano
    assert mock_card.player_id is None
    # Se actualiza event_active al nombre del set
    assert mock_game.event_active == "Tommy Beresford"


@pytest.mark.asyncio
async def test_add_card_to_set_success_deck_row_none(mock_db):
    """Si Deck no tiene fila, igual debe completar y emitir eventos."""
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 210, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="7")
    mock_card = MagicMock(card_id=210, player_id=1, game_id=1, card_type="detective", description="7", discarded=False)
    sc1 = MagicMock(card_id=210)
    card_in_set = MagicMock(card_id=210, description="7", card_type="detective")
    secret1 = MagicMock(secret_id=701, description="Sx", player_id=2, revealed=False)

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = mock_card
    q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = None
    q_setcards = MagicMock(); q_setcards.filter.return_value.all.return_value = [sc1]
    q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [card_in_set]
    q_secrets = MagicMock(); q_secrets.filter.return_value.all.return_value = [secret1]
    q_remaining = MagicMock(); q_remaining.filter.return_value.all.return_value = []

    mock_db.query.side_effect = [q_game, q_set, q_card, q_deck, q_setcards, q_cards, q_secrets, q_remaining]

    with patch('app.crud.manager.broadcast', new_callable=AsyncMock) as mock_broadcast, \
         patch('app.crud.jsonable_encoder', side_effect=lambda x: x):
        res = await choose_set_event_logic(choose_data, mock_db)

    assert res["event_executed"] == "detective_set_extended"
    assert mock_broadcast.await_count == 2


@pytest.mark.asyncio
async def test_add_card_to_set_error_set_not_found(mock_db):
    """Si el set no existe => 404"""
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 999, "card_id": 211, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = None

    mock_db.query.side_effect = [q_game, q_set]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 404
    assert "Set no encontrado" in exc_info.value.detail


@pytest.mark.asyncio
async def test_add_card_to_set_error_card_not_found(mock_db):
    """Si la carta no es válida/propia => 404"""
    choose_data = {"player_id": 1, "game_id": 1, "set_id": 101, "card_id": 212, "event_type": "add_card_to_set"}

    mock_game = MagicMock(game_id=1, turn_player_id=1)
    mock_set = MagicMock(set_id=101, game_id=1, player_id=1, status="played", detective_type="7")

    q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
    q_set = MagicMock(); q_set.filter.return_value.first.return_value = mock_set
    q_card = MagicMock(); q_card.filter.return_value.first.return_value = None

    mock_db.query.side_effect = [q_game, q_set, q_card]

    with pytest.raises(HTTPException) as exc_info:
        await choose_set_event_logic(choose_data, mock_db)
    assert exc_info.value.status_code == 404
    assert "Carta no válida" in exc_info.value.detail