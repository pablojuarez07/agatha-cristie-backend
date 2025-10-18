import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.models import Card, Deck, Game, Player
from app.crud import play_early_train_to_paddington, discard_cards_logic


@pytest.mark.asyncio
async def test_early_train_moves_six_and_deletes_event_and_broadcasts():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, event_card_id = 10, 77, 500

    # Game
    mock_game = MagicMock(spec=Game)
    # max position_discard = 5 => next_pos debe iniciar en 6
    mock_max_pos = MagicMock()
    mock_max_pos.__getitem__.return_value = 5

    # 6 cartas "encima" del mazo regular (position_regular 1..6)
    top_decks = [MagicMock(spec=Deck) for _ in range(6)]
    for i, d in enumerate(top_decks, start=1):
        d.game_id = game_id
        d.card_id = 1000 + i
        d.position_regular = i
        d.discarded = False
        d.taken = False
        d.draft = False
    top_cards = [MagicMock(spec=Card) for _ in range(6)]
    for i, c in enumerate(top_cards, start=1):
        c.card_id = 1000 + i
        c.game_id = game_id
        c.player_id = None
        c.discarded = False
        c.card_type = "detective"
        c.description = f"D{i}"

    top_rows = list(zip(top_decks, top_cards))

    # discarded list que debe usarse para serializar (la query join Deck)
    discarded_cards_return = top_cards[:]  # mismas cartas movidas

    # Event card y su fila en Deck (a eliminar)
    ev_card = MagicMock(spec=Card)
    ev_card.card_id = event_card_id
    ev_card.game_id = game_id
    ev_deck = MagicMock(spec=Deck)
    ev_deck.card_id = event_card_id
    ev_deck.game_id = game_id

    # Mano del jugador resultante (sin la carta evento)
    remaining_hand_cards = [
        MagicMock(spec=Card), MagicMock(spec=Card)
    ]
    for i, c in enumerate(remaining_hand_cards, start=1):
        c.card_id = 2000 + i
        c.game_id = game_id
        c.player_id = player_id
        c.discarded = False
        c.card_type = "detective"
        c.description = f"R{i}"

    # Armar la secuencia de db.query(...) en el orden que se llama en la función
    q_game_1 = MagicMock(); q_game_1.filter.return_value.first.return_value = mock_game
    q_max = MagicMock(); q_max.filter.return_value.order_by.return_value.first.return_value = mock_max_pos
    q_top = MagicMock(); (
        q_top.join.return_value
            .filter.return_value
            .order_by.return_value
            .limit.return_value
            .all
    ).return_value = top_rows
    q_disc_join = MagicMock(); (
        q_disc_join.join.return_value
            .filter.return_value
            .order_by.return_value
            .all
    ).return_value = discarded_cards_return
    q_ev_card = MagicMock(); q_ev_card.filter.return_value.first.return_value = ev_card
    q_ev_deck = MagicMock(); q_ev_deck.filter.return_value.first.return_value = ev_deck
    q_player_hand = MagicMock(); (
        q_player_hand.filter.return_value.all
    ).return_value = remaining_hand_cards
    q_game_2 = MagicMock(); q_game_2.filter.return_value.first.return_value = mock_game

    mock_db.query.side_effect = [
        q_game_1,      # Game (set event_active)
        q_max,         # Max position_discard
        q_top,         # Top 6 from regular
        q_disc_join,   # Discarded for serialization
        q_ev_card,     # Event card by id
        q_ev_deck,     # Deck row for event card
        q_player_hand, # Player remaining hand
        q_game_2       # Game (clear event_active)
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as broadcast_mock:
        # Act
        res = await play_early_train_to_paddington(player_id, game_id, event_card_id, mock_db)

    # Assert - cambios en Deck/Cartas
    # next_pos inicia en 6 -> pos finales: 6..11
    for i, (d, c) in enumerate(top_rows, start=6):
        assert d.position_regular is None
        assert d.discarded is True
        assert d.position_discard == i
        assert c.discarded is True

    # Se elimina carta de evento y su fila de Deck
    deletes = [call_args.args[0] for call_args in mock_db.delete.call_args_list]
    assert ev_deck in deletes
    assert ev_card in deletes

    # event_active queda en None
    assert hasattr(mock_game, "event_active")
    set_values = [kwargs.get('event_active') for _, kwargs in mock_game.mock_calls if 'event_active' in kwargs]

    # Broadcast: permitir múltiples emisiones, validar la de 'jugador_descarta'
    calls_payloads = [c.args[0] for c in getattr(broadcast_mock, "await_args_list", [])]
    jugador_calls = [p for p in calls_payloads if isinstance(p, dict) and p.get("titulo") == "jugador_descarta"]
    assert len(jugador_calls) >= 1
    sent = jugador_calls[-1]
    assert sent["titulo"] == "jugador_descarta"
    assert sent["datos"]["game_id"] == game_id
    assert sent["datos"]["player_id"] == player_id
    assert isinstance(sent["datos"]["discarded_cards"], list)
    assert isinstance(sent["datos"]["remaining_hand"], list)

    # Respuesta
    assert res["event_name"] == "Early Train To Paddington"
    assert res["game_id"] == game_id
    assert res["player_id"] == player_id
    assert isinstance(res["discarded_cards"], list)
    assert isinstance(res["remaining_hand"], list)


@pytest.mark.asyncio
async def test_early_train_moves_less_than_six_when_insufficient_regular_cards():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, event_card_id = 3, 4, 900

    mock_game = MagicMock(spec=Game)
    mock_max_pos = MagicMock(); mock_max_pos.__getitem__.return_value = 0  # next_pos = 1

    # Solo 3 cartas disponibles
    top_decks = [MagicMock(spec=Deck) for _ in range(3)]
    top_cards = [MagicMock(spec=Card) for _ in range(3)]
    for i, (d, c) in enumerate(zip(top_decks, top_cards), start=1):
        d.game_id = game_id; d.card_id = 300 + i; d.position_regular = i
        d.discarded = False; d.taken = False; d.draft = False
        c.card_id = 300 + i; c.game_id = game_id; c.player_id = None
        c.discarded = False; c.card_type = "detective"; c.description = f"D{i}"

    top_rows = list(zip(top_decks, top_cards))
    discarded_cards_return = top_cards[:]

    ev_card = MagicMock(spec=Card); ev_card.card_id = event_card_id; ev_card.game_id = game_id
    ev_deck = MagicMock(spec=Deck); ev_deck.card_id = event_card_id; ev_deck.game_id = game_id

    q_game_1 = MagicMock(); q_game_1.filter.return_value.first.return_value = mock_game
    q_max = MagicMock(); q_max.filter.return_value.order_by.return_value.first.return_value = mock_max_pos
    q_top = MagicMock(); (
        q_top.join.return_value
            .filter.return_value
            .order_by.return_value
            .limit.return_value
            .all
    ).return_value = top_rows
    q_disc_join = MagicMock(); (
        q_disc_join.join.return_value
            .filter.return_value
            .order_by.return_value
            .all
    ).return_value = discarded_cards_return
    q_ev_card = MagicMock(); q_ev_card.filter.return_value.first.return_value = ev_card
    q_ev_deck = MagicMock(); q_ev_deck.filter.return_value.first.return_value = ev_deck
    q_player_hand = MagicMock(); q_player_hand.filter.return_value.all.return_value = []
    q_game_2 = MagicMock(); q_game_2.filter.return_value.first.return_value = mock_game

    mock_db.query.side_effect = [
        q_game_1, q_max, q_top, q_disc_join, q_ev_card, q_ev_deck, q_player_hand, q_game_2
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()):
        # Act
        res = await play_early_train_to_paddington(player_id, game_id, event_card_id, mock_db)

    # Assert: solo 3 movidas, posiciones 1..3
    for i, (d, c) in enumerate(top_rows, start=1):
        assert d.position_regular is None
        assert d.discarded is True
        assert d.position_discard == i
        assert c.discarded is True

    assert res["event_name"] == "Early Train To Paddington"


@pytest.mark.asyncio
async def test_discard_logic_triggers_early_train_and_excludes_event_from_discard_pile():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id = 11, 22
    early_event_card_id = 777

    # Jugador existe
    q_player = MagicMock()
    q_player.filter.return_value.first.return_value = MagicMock(spec=Player)

    # Cartas válidas a descartar: contiene solo el evento '24'
    early_card = MagicMock(spec=Card)
    early_card.card_id = early_event_card_id
    early_card.player_id = player_id
    early_card.game_id = game_id
    early_card.discarded = False
    early_card.card_type = "event"
    early_card.description = "24"

    q_valid_cards = MagicMock()
    q_valid_cards.filter.return_value.all.return_value = [early_card]

    # Al terminar, la mano actualizada
    updated_hand = {"player_id": player_id, "game_id": game_id, "hand": []}

    # Los descartes globales NO incluyen la carta '24' eliminada
    disc_c1 = MagicMock(spec=Card); disc_c1.card_id = 9001; disc_c1.game_id = game_id; disc_c1.card_type = "detective"; disc_c1.description = "X"
    discarded_cards_after = [disc_c1]

    # Queries para discarded_cards (join) se llaman 1 vez en la ruta early-only
    q_disc_join = MagicMock()
    (
        q_disc_join.join.return_value
        .filter.return_value
        .order_by.return_value
        .all
    ).return_value = discarded_cards_after

    # Armar side_effect para db.query: Player, Card(valid), Card.join(discarded)
    mock_db.query.side_effect = [q_player, q_valid_cards, q_disc_join]

    with patch("app.crud.play_early_train_to_paddington", new=AsyncMock()) as early_mock, \
         patch("app.crud.get_player_hand_logic", return_value=updated_hand) as get_hand_mock, \
         patch("app.crud.manager.broadcast", new=AsyncMock()) as broadcast_mock:

        # Act
        res = await discard_cards_logic({
            "player_id": player_id,
            "game_id": game_id,
            "card_ids": [early_event_card_id]  # Se descarta solo el evento 24
        }, mock_db)

    # Assert: se ejecutó el evento
    early_mock.assert_awaited_once_with(player_id, game_id, early_event_card_id, mock_db)

    # No se procesó ningún otro descarte (ruta early-only)
    get_hand_mock.assert_called_once()
    assert res["player_id"] == player_id
    assert res["game_id"] == game_id
    assert res["remaining_hand"] == updated_hand["hand"]
    assert isinstance(res["discarded_cards"], list)
    # Verificamos que no haya ninguna carta con description "24" en descartes retornados
    assert all(dc["description"] != "24" for dc in res["discarded_cards"])

    # Broadcast de jugador_descarta enviado
    calls_payloads = [c.args[0] for c in getattr(broadcast_mock, "await_args_list", [])]
    jugador_calls = [p for p in calls_payloads if isinstance(p, dict) and p.get("titulo") == "jugador_descarta"]
    assert len(jugador_calls) >= 1
    sent = jugador_calls[-1]
    assert sent["titulo"] == "jugador_descarta"
    assert sent["datos"]["game_id"] == game_id
    assert sent["datos"]["player_id"] == player_id


@pytest.mark.asyncio
async def test_early_train_no_regular_cards_deletes_event_and_broadcasts_with_empty_discard():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, event_card_id = 2, 99, 1234

    mock_game = MagicMock(spec=Game)

    # Sin historial de descartes previo -> next_pos parte en 1
    mock_max_pos = MagicMock()
    mock_max_pos.__getitem__.side_effect = KeyError  # no indexable, para forzar manejo defensivo
    # El .first() devolverá None directamente
    q_max = MagicMock()
    q_max.filter.return_value.order_by.return_value.first.return_value = None

    # No hay cartas disponibles en el mazo regular
    q_top = MagicMock()
    (
        q_top.join.return_value
        .filter.return_value
        .order_by.return_value
        .limit.return_value
        .all
    ).return_value = []

    # Lista de descartes actual (vacía)
    q_disc_join = MagicMock()
    (
        q_disc_join.join.return_value
        .filter.return_value
        .order_by.return_value
        .all
    ).return_value = []

    # Carta de evento existe, pero su fila en Deck no (prueba rama sin ev_deck)
    ev_card = MagicMock(spec=Card); ev_card.card_id = event_card_id; ev_card.game_id = game_id
    q_ev_card = MagicMock(); q_ev_card.filter.return_value.first.return_value = ev_card
    q_ev_deck = MagicMock(); q_ev_deck.filter.return_value.first.return_value = None

    # Mano remanente del jugador
    q_player_hand = MagicMock(); q_player_hand.filter.return_value.all.return_value = []
    q_game_1 = MagicMock(); q_game_1.filter.return_value.first.return_value = mock_game
    q_game_2 = MagicMock(); q_game_2.filter.return_value.first.return_value = mock_game

    mock_db.query.side_effect = [
        q_game_1,    # set event_active
        q_max,       # max_pos None
        q_top,       # no hay cartas en regular
        q_disc_join, # descartes para serializar
        q_ev_card,   # evento por id
        q_ev_deck,   # deck del evento (None)
        q_player_hand,
        q_game_2     # limpiar event_active
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        res = await play_early_train_to_paddington(player_id, game_id, event_card_id, mock_db)

    # Debe haberse eliminado solo la carta de evento
    deletes = [args.args[0] for args in mock_db.delete.call_args_list]
    assert ev_card in deletes

    # Broadcast enviado con descartes vacíos (permitir múltiples emisiones)
    calls_payloads = [c.args[0] for c in getattr(b, "await_args_list", [])]
    jugador_calls = [p for p in calls_payloads if isinstance(p, dict) and p.get("titulo") == "jugador_descarta"]
    assert len(jugador_calls) >= 1
    sent = jugador_calls[-1]
    assert sent["titulo"] == "jugador_descarta"
    assert sent["datos"]["game_id"] == game_id
    assert sent["datos"]["player_id"] == player_id
    assert sent["datos"]["discarded_cards"] == []
    assert sent["datos"]["remaining_hand"] == []

    # Respuesta coherente
    assert res["event_name"] == "Early Train To Paddington"
    assert isinstance(res["discarded_cards"], list)


@pytest.mark.asyncio
async def test_early_train_next_pos_starts_at_one_when_no_previous_discards():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id, event_card_id = 8, 8, 808

    mock_game = MagicMock(spec=Game)
    # Sin descartes previos -> max_pos = None
    q_max = MagicMock(); q_max.filter.return_value.order_by.return_value.first.return_value = None

    # Solo 2 cartas disponibles para mover (deben ir a posiciones 1 y 2)
    top_decks = [MagicMock(spec=Deck) for _ in range(2)]
    top_cards = [MagicMock(spec=Card) for _ in range(2)]
    for i, (d, c) in enumerate(zip(top_decks, top_cards), start=1):
        d.game_id = game_id; d.card_id = 800 + i; d.position_regular = i
        d.discarded = False; d.taken = False; d.draft = False
        c.card_id = 800 + i; c.game_id = game_id; c.player_id = None
        c.discarded = False; c.card_type = "detective"; c.description = f"D{i}"
    top_rows = list(zip(top_decks, top_cards))

    # join de descartes devuelve esas mismas 2 cartas
    q_disc_join = MagicMock()
    (
        q_disc_join.join.return_value
        .filter.return_value
        .order_by.return_value
        .all
    ).return_value = top_cards[:]

    ev_card = MagicMock(spec=Card); ev_card.card_id = event_card_id; ev_card.game_id = game_id
    ev_deck = MagicMock(spec=Deck); ev_deck.card_id = event_card_id; ev_deck.game_id = game_id

    q_game_1 = MagicMock(); q_game_1.filter.return_value.first.return_value = mock_game
    q_top = MagicMock(); (
        q_top.join.return_value
            .filter.return_value
            .order_by.return_value
            .limit.return_value
            .all
    ).return_value = top_rows
    q_ev_card = MagicMock(); q_ev_card.filter.return_value.first.return_value = ev_card
    q_ev_deck = MagicMock(); q_ev_deck.filter.return_value.first.return_value = ev_deck
    q_player_hand = MagicMock(); q_player_hand.filter.return_value.all.return_value = []
    q_game_2 = MagicMock(); q_game_2.filter.return_value.first.return_value = mock_game

    mock_db.query.side_effect = [
        q_game_1, q_max, q_top, q_disc_join, q_ev_card, q_ev_deck, q_player_hand, q_game_2
    ]

    with patch("app.crud.manager.broadcast", new=AsyncMock()):
        res = await play_early_train_to_paddington(player_id, game_id, event_card_id, mock_db)

    # Posiciones esperadas: 1, 2
    for expected_pos, (d, c) in enumerate(top_rows, start=1):
        assert d.position_regular is None
        assert d.discarded is True
        assert d.position_discard == expected_pos
        assert c.discarded is True

    assert res["event_name"] == "Early Train To Paddington"


@pytest.mark.asyncio
async def test_discard_logic_mixed_early_and_normal_cards_positions_and_broadcast():
    # Arrange
    mock_db = MagicMock()
    player_id, game_id = 12, 13
    early_event_card_id = 2400  # description "24"
    normal1_id, normal2_id = 3001, 3002

    # Player existe
    q_player = MagicMock(); q_player.filter.return_value.first.return_value = MagicMock(spec=Player)

    # valid_cards: incluye el evento 24 y dos normales
    early_card = MagicMock(spec=Card); early_card.card_id = early_event_card_id; early_card.player_id = player_id
    early_card.game_id = game_id; early_card.discarded = False; early_card.card_type = "event"; early_card.description = "24"

    norm1 = MagicMock(spec=Card); norm1.card_id = normal1_id; norm1.player_id = player_id
    norm1.game_id = game_id; norm1.discarded = False; norm1.card_type = "detective"; norm1.description = "N1"

    norm2 = MagicMock(spec=Card); norm2.card_id = normal2_id; norm2.player_id = player_id
    norm2.game_id = game_id; norm2.discarded = False; norm2.card_type = "detective"; norm2.description = "N2"

    q_valid = MagicMock(); q_valid.filter.return_value.all.return_value = [early_card, norm1, norm2]

    # early train se ejecuta (mock)
    with patch("app.crud.play_early_train_to_paddington", new=AsyncMock()) as early_mock, \
         patch("app.crud.manager.broadcast", new=AsyncMock()) as b, \
         patch("app.crud.get_player_hand_logic", return_value={"player_id": player_id, "game_id": game_id, "hand": [{"x": 1}]}):
        # max_pos actual = 10 -> siguientes serán 11 y 12
        mock_max_pos = MagicMock(); mock_max_pos.__getitem__.return_value = 10
        q_max = MagicMock(); q_max.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

        # Deck rows: existe para norm1, no existe para norm2 (crea nueva)
        deck_row_norm1 = MagicMock(spec=Deck); deck_row_norm1.card_id = normal1_id; deck_row_norm1.game_id = game_id
        q_deck = MagicMock()
        q_deck.filter.return_value.order_by.return_value.first.side_effect = [deck_row_norm1, None]

        # discarded_cards join (luego del commit)
        disc_c_old = MagicMock(spec=Card); disc_c_old.card_id = 9; disc_c_old.game_id = game_id; disc_c_old.card_type = "detective"; disc_c_old.description = "OLD"
        disc_c_n1 = MagicMock(spec=Card); disc_c_n1.card_id = normal1_id; disc_c_n1.game_id = game_id; disc_c_n1.card_type = "detective"; disc_c_n1.description = "N1"
        disc_c_n2 = MagicMock(spec=Card); disc_c_n2.card_id = normal2_id; disc_c_n2.game_id = game_id; disc_c_n2.card_type = "detective"; disc_c_n2.description = "N2"
        q_disc_join = MagicMock()
        (
            q_disc_join.join.return_value
            .filter.return_value
            .order_by.return_value
            .all
        ).return_value = [disc_c_old, disc_c_n1, disc_c_n2]

        # Orden de llamadas a db.query en discard_cards_logic
        mock_db.query.side_effect = [
            q_player,    # Player
            q_valid,     # valid_cards
            q_max,       # Deck.position_discard -> max_pos
            q_deck,      # Deck row para norm1
            q_deck,      # Deck row para norm2 (None)
            q_disc_join, # discarded join para respuesta (1ra vez)
            q_disc_join  # la función consulta dos veces los descartes
        ]

        # Act
        res = await discard_cards_logic({
            "player_id": player_id,
            "game_id": game_id,
            "card_ids": [early_event_card_id, normal1_id, normal2_id]
        }, mock_db)

    # Assert: early train ejecutado
    early_mock.assert_awaited_once_with(player_id, game_id, early_event_card_id, mock_db)

    # Normales fueron marcadas como descartadas y sacadas de la mano
    assert norm1.discarded is True and norm1.player_id is None
    assert norm2.discarded is True and norm2.player_id is None

    # Posiciones de descarte asignadas correctamente: 11 y 12
    assert deck_row_norm1.discarded is True
    assert deck_row_norm1.position_regular is None
    assert deck_row_norm1.position_discard == 11

    # Para norm2 se creó una fila nueva en Deck
    # Verificar el objeto pasado a db.add
    add_calls = mock_db.add.call_args_list
    assert len(add_calls) == 1
    created_deck_obj = add_calls[0].args[0]
    assert isinstance(created_deck_obj, Deck)
    assert created_deck_obj.game_id == game_id
    assert created_deck_obj.card_id == normal2_id
    assert created_deck_obj.discarded is True
    assert created_deck_obj.position_discard == 12
    assert created_deck_obj.position_regular is None
    assert created_deck_obj.draft is False and created_deck_obj.taken is False

    # Broadcast enviado y respuesta coherente
    assert res["player_id"] == player_id and res["game_id"] == game_id
    assert isinstance(res["remaining_hand"], list)
    assert all(dc["description"] != "24" for dc in res["discarded_cards"])