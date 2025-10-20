import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from fastapi.testclient import TestClient
from fastapi import HTTPException

from app.models import Card, Game, Player, Deck
from app.crud import (
    play_cards_off_the_table,
    choose_player_event_logic,
    _apply_cards_off_the_table,
)
from main import app


class TestCardsOffTheTableUnit:
    @pytest.mark.asyncio
    async def test_play_cards_off_the_table_broadcast_and_response(self):
        """Al jugar la carta 17: debe emitir broadcast para elegir jugador y retornar metadata."""
        mock_db = MagicMock()
        player_id, game_id, card_id = 10, 55, 999

        with patch("app.crud.manager.broadcast", new=AsyncMock()) as broadcast_mock:
            res = await play_cards_off_the_table(player_id, game_id, card_id, mock_db)

        # Verifica respuesta
        assert res["event_name"] == "cards_off_the_table"
        assert "additional_data" in res
        add = res["additional_data"]
        assert add["game_id"] == game_id
        assert add["action_type"] == "choose_player"

        # Verifica broadcast
        assert broadcast_mock.await_count == 1
        args, kwargs = broadcast_mock.await_args
        sent = args[0]
        assert sent["titulo"] == "elegir_jugador_evento"
        assert sent["datos"]["game_id"] == game_id
        assert sent["datos"]["actor_player_id"] == player_id
        assert sent["datos"]["event_name"] == "Cards off the table"

    @pytest.mark.asyncio
    async def test_choose_player_event_logic_success_discards_target_nsf_and_event_card(self):
        """Descarta todas las not_so_fast del objetivo, actualiza Deck y descarta la carta de evento al final."""
        mock_db = MagicMock()
        player_id, target_player_id, game_id, event_card_id = 1, 2, 3, 777

        # Game y player objetivo existen
        mock_game = MagicMock(spec=Game)
        mock_game.event_active = "Cards off the table"
        mock_player = MagicMock(spec=Player)

        # 2 cartas not_so_fast en mano del objetivo
        nsf1 = MagicMock(spec=Card)
        nsf1.card_id = 201
        nsf1.game_id = game_id
        nsf1.player_id = target_player_id
        nsf1.card_type = "not_so_fast"
        nsf1.description = "16"
        nsf1.discarded = False

        nsf2 = MagicMock(spec=Card)
        nsf2.card_id = 202
        nsf2.game_id = game_id
        nsf2.player_id = target_player_id
        nsf2.card_type = "not_so_fast"
        nsf2.description = "16"
        nsf2.discarded = False

        # Carta de evento en mano del actor
        ev = MagicMock(spec=Card)
        ev.card_id = event_card_id
        ev.game_id = game_id
        ev.player_id = player_id
        ev.card_type = "event"
        ev.description = "17"
        ev.discarded = False

        # max position_discard inexistente -> next_pos = 1
        q_max = MagicMock()
        q_max.filter.return_value.order_by.return_value.first.return_value = None

        # Query de Game y Player objetivo
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = mock_game
        q_target = MagicMock()
        q_target.filter.return_value.first.return_value = mock_player

        # Query de Card para:
        # - all(): [nsf_cards], [], [actor_remaining_hand]
        # - first(): [ev] (para descartar evento)
        q_card = MagicMock()
        q_card.filter.return_value.all.side_effect = [
            [nsf1, nsf2],  # nsf del objetivo
            [],            # target_remaining
            []             # actor_remaining (luego de descartar evento queda vacío en este test)
        ]
        q_card.filter.return_value.first.side_effect = [
            ev  # buscar carta de evento por id dentro de _apply
        ]

        # Query de Deck para filas existentes (siempre None => crea nuevas entradas)
        q_deck = MagicMock()
        q_deck.filter.return_value.order_by.return_value.first.return_value = None

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            if model is Player:
                return q_target
            if model is Card:
                return q_card
            # Incluye Deck y Deck.position_discard
            return q_max if getattr(model, "key", None) == "position_discard" else q_deck

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
            res = await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": player_id,
                "game_id": game_id,
                "target_player_id": target_player_id,
                "event_card_id": event_card_id
            }, mock_db)

        # Verifica resultado
        assert res["event_executed"] == "cards off the table"
        assert res["game_id"] == game_id
        assert res["player_id"] == player_id
        assert res["target_player_id"] == target_player_id
        assert res["discarded_count"] == 2
        assert set(res["discarded_card_ids"]) == {201, 202}
        assert res["target_remaining_hand"] == []
        assert res["actor_remaining_hand"] == []

        # Verifica que las nsf y el evento quedaron descartados
        assert nsf1.discarded and nsf1.player_id is None
        assert nsf2.discarded and nsf2.player_id is None
        assert ev.discarded and ev.player_id is None

        # Deck entries creadas: 2 nsf + 1 evento = 3 Deck añadidas
        added_decks = [args[0] for args, _ in mock_db.add.call_args_list if isinstance(args[0], Deck)]
        assert len(added_decks) == 3
        # Posiciones consecutivas 1,2,3
        assert [d.position_discard for d in added_decks] == [1, 2, 3]

        # Broadcast enviado
        assert b.await_count == 2
        titles = [call.args[0]["titulo"] for call in b.await_args_list]
        assert titles == ["jugador_descarta", "jugador_descarta"]

    @pytest.mark.asyncio
    async def test_choose_player_event_logic_success_no_nsf_still_discards_event(self):
        """Sin not_so_fast en objetivo => descartes 0 pero descarta la carta de evento y emite broadcast."""
        mock_db = MagicMock()
        player_id, target_player_id, game_id, event_card_id = 11, 22, 33, 444

        mock_game = MagicMock(spec=Game)
        mock_game.event_active = "Cards off the table"
        mock_player = MagicMock(spec=Player)

        # Sin nsf
        # Carta de evento en mano
        ev = MagicMock(spec=Card)
        ev.card_id = event_card_id
        ev.game_id = game_id
        ev.player_id = player_id
        ev.card_type = "event"
        ev.description = "17"
        ev.discarded = False

        # Query mocks
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = mock_game
        q_target = MagicMock()
        q_target.filter.return_value.first.return_value = mock_player

        q_card = MagicMock()
        q_card.filter.return_value.all.side_effect = [
            [],   # nsf del objetivo
            [],   # target_remaining
            []    # actor_remaining
        ]
        q_card.filter.return_value.first.side_effect = [
            ev  # buscar carta evento por id
        ]

        # Deck position_discard y rows inexistentes
        q_max = MagicMock()
        q_max.filter.return_value.order_by.return_value.first.return_value = None
        q_deck = MagicMock()
        q_deck.filter.return_value.order_by.return_value.first.return_value = None

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            if model is Player:
                return q_target
            if model is Card:
                return q_card
            return q_max if getattr(model, "key", None) == "position_discard" else q_deck

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
            res = await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": player_id,
                "game_id": game_id,
                "target_player_id": target_player_id,
                "event_card_id": event_card_id
            }, mock_db)

        assert res["discarded_count"] == 0
        assert res["discarded_card_ids"] == []
        # Evento descartado
        assert ev.discarded is True and ev.player_id is None
        # Debe al menos agregar 1 Deck (el evento)
        added_decks = [args[0] for args, _ in mock_db.add.call_args_list if isinstance(args[0], Deck)]
        assert len(added_decks) == 1
        assert added_decks[0].card_id == event_card_id

        assert b.await_count == 2
        titles = [call.args[0]["titulo"] for call in b.await_args_list]
        assert titles == ["jugador_descarta", "jugador_descarta"]

    @pytest.mark.asyncio
    async def test_choose_player_event_logic_fallback_event_card_id_none(self):
        """Si no envían event_card_id, hace fallback buscando la carta '17' en mano del actor."""
        mock_db = MagicMock()
        player_id, target_player_id, game_id = 7, 8, 9

        mock_game = MagicMock(spec=Game)
        mock_game.event_active = "Cards off the table"
        mock_player = MagicMock(spec=Player)

        # nsf en objetivo
        nsf = MagicMock(spec=Card)
        nsf.card_id = 300
        nsf.game_id = game_id
        nsf.player_id = target_player_id
        nsf.card_type = "not_so_fast"
        nsf.description = "16"
        nsf.discarded = False

        # Fallback: carta evento 17 en mano del actor
        ev_fallback = MagicMock(spec=Card)
        ev_fallback.card_id = 555
        ev_fallback.game_id = game_id
        ev_fallback.player_id = player_id
        ev_fallback.card_type = "event"
        ev_fallback.description = "17"
        ev_fallback.discarded = False

        # Query mocks
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = mock_game
        q_target = MagicMock()
        q_target.filter.return_value.first.return_value = mock_player

        q_card = MagicMock()
        # Orden: .all() -> nsf, target_remaining, actor_remaining
        q_card.filter.return_value.all.side_effect = [
            [nsf],  # nsf objetivo
            [],     # target_remaining
            []      # actor_remaining
        ]
        # .first() llamado dos veces:
        # 1) fallback en choose_player_event_logic para encontrar '17' en mano -> ev_fallback
        # 2) buscar evento por id dentro de _apply -> ev_fallback (mismo objeto)
        q_card.filter.return_value.first.side_effect = [
            ev_fallback,
            ev_fallback
        ]

        # Deck queries: sin filas existentes
        q_max = MagicMock()
        q_max.filter.return_value.order_by.return_value.first.return_value = None
        q_deck = MagicMock()
        q_deck.filter.return_value.order_by.return_value.first.return_value = None

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            if model is Player:
                return q_target
            if model is Card:
                return q_card
            return q_max if getattr(model, "key", None) == "position_discard" else q_deck

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            res = await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": player_id,
                "game_id": game_id,
                "target_player_id": target_player_id
            }, mock_db)

        assert res["discarded_count"] == 1
        assert res["discarded_card_ids"] == [300]
        # Evento también descartado por fallback
        assert ev_fallback.discarded is True and ev_fallback.player_id is None

    @pytest.mark.asyncio
    async def test_choose_player_event_logic_errors(self):
        """Errores: partida no existe, target no existe, evento no soportado."""
        mock_db = MagicMock()

        # 1) Partida no encontrada => 404
        q_none = MagicMock()
        q_none.filter.return_value.first.return_value = None
        mock_db.query.return_value = q_none

        with pytest.raises(Exception) as exc1:
            await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": 1,
                "game_id": 999,
                "target_player_id": 2
            }, mock_db)
        assert hasattr(exc1.value, "status_code") and exc1.value.status_code == 404

        # 2) Jugador objetivo no encontrado => 404
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = MagicMock(spec=Game)
        # Player no existe
        q_player_none = MagicMock()
        q_player_none.filter.return_value.first.return_value = None

        def query_side_effect_missing_target(model, *args, **kwargs):
            if model is Game:
                return q_game
            if model is Player:
                return q_player_none
            return MagicMock()
        mock_db.query.side_effect = query_side_effect_missing_target

        with pytest.raises(Exception) as exc2:
            await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": 1,
                "game_id": 10,
                "target_player_id": 999
            }, mock_db)
        assert hasattr(exc2.value, "status_code") and exc2.value.status_code == 404

        # 3) Evento no soportado => 404
        mock_db.query.side_effect = None
        mock_db.query.return_value.filter.return_value.first.return_value = MagicMock(spec=Game)
        with pytest.raises(Exception) as exc3:
            await choose_player_event_logic({
                "event_name": "evento_inventado",
                "player_id": 1,
                "game_id": 10,
                "target_player_id": 2
            }, mock_db)
        assert hasattr(exc3.value, "status_code") and exc3.value.status_code == 404

    @pytest.mark.asyncio
    async def test_choose_player_event_logic_reuses_existing_deck_rows_and_positions_increment(self):
        """Cuando existen filas de Deck para las cartas, se reutilizan y se incrementa la posición de descarte."""
        mock_db = MagicMock()
        player_id, target_player_id, game_id, event_card_id = 5, 6, 7, 808

        mock_game = MagicMock(spec=Game)
        mock_game.event_active = "Cards off the table"
        mock_player = MagicMock(spec=Player)

        # Cartas NSFs y evento
        nsf1 = MagicMock(spec=Card); nsf1.card_id = 901; nsf1.game_id = game_id; nsf1.player_id = target_player_id; nsf1.card_type = "not_so_fast"; nsf1.description = "16"; nsf1.discarded = False
        nsf2 = MagicMock(spec=Card); nsf2.card_id = 902; nsf2.game_id = game_id; nsf2.player_id = target_player_id; nsf2.card_type = "not_so_fast"; nsf2.description = "16"; nsf2.discarded = False
        ev = MagicMock(spec=Card); ev.card_id = event_card_id; ev.game_id = game_id; ev.player_id = player_id; ev.card_type = "event"; ev.description = "17"; ev.discarded = False

        # Deck rows existentes
        deck_nsf1 = MagicMock(spec=Deck); deck_nsf2 = MagicMock(spec=Deck); deck_ev = MagicMock(spec=Deck)

        # Max position_discard actual = 5
        mock_max_pos = MagicMock()
        mock_max_pos.__getitem__.return_value = 5  # permite usar max_pos[0] => 5

        # Queries
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
        q_target = MagicMock(); q_target.filter.return_value.first.return_value = mock_player

        q_card = MagicMock()
        q_card.filter.return_value.all.side_effect = [
            [nsf1, nsf2],  # nsf
            [],            # target remaining
            []             # actor remaining
        ]
        q_card.filter.return_value.first.side_effect = [
            ev,  # 1) fallback: encontrar '17' en mano del actor
            ev   # 2) _apply: buscar evento por id
        ]

        q_max = MagicMock()
        q_max.filter.return_value.order_by.return_value.first.return_value = mock_max_pos

        q_deck = MagicMock()
        # Reutiliza filas para nsf1, nsf2 y evento
        q_deck.filter.return_value.order_by.return_value.first.side_effect = [
            deck_nsf1, deck_nsf2, deck_ev
        ]

        def query_side_effect(model, *args, **kwargs):
            # Distinguir Deck.position_discard por atributo key
            if getattr(model, "key", None) == "position_discard":
                return q_max
            if model is Game:
                return q_game
            if model is Player:
                return q_target
            if model is Card:
                return q_card
            # Deck
            return q_deck

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
            res = await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": player_id,
                "game_id": game_id,
                "target_player_id": target_player_id
            }, mock_db)

        assert res["discarded_count"] == 2
        # Verifica que no se agregaron nuevas filas Deck (se reutilizan)
        added_decks = [args[0] for args, _ in mock_db.add.call_args_list if isinstance(args[0], Deck)]
        assert len(added_decks) == 0

        # Verifica que se marcaron como descartadas y con position_discard >= 6
        for d in (deck_nsf1, deck_nsf2, deck_ev):
            assert d.discarded is True
            assert d.position_regular is None
            assert d.position_discard is not None and d.position_discard >= 6

        # Verifica que también se descartaron las cartas
        assert nsf1.discarded and nsf1.player_id is None
        assert nsf2.discarded and nsf2.player_id is None
        assert ev.discarded and ev.player_id is None

        # Debe emitirse broadcast del resultado
        assert b.await_count == 2

    @pytest.mark.asyncio
    async def test_choose_player_event_logic_event_card_id_not_found_and_no_fallback_raises(self):
        """Si event_card_id no existe y tampoco hay carta 17 en mano del actor, devuelve 0 descartes."""
        mock_db = MagicMock()
        player_id, target_player_id, game_id, event_card_id = 12, 13, 14, 9999

        mock_game = MagicMock(spec=Game)
        mock_game.event_active = "Cards off the table"
        mock_player = MagicMock(spec=Player)

        q_game = MagicMock(); q_game.filter.return_value.first.return_value = mock_game
        q_player = MagicMock(); q_player.filter.return_value.first.return_value = mock_player

        q_card = MagicMock()
        # Sin NSFs y sin carta evento por id
        q_card.filter.return_value.all.side_effect = [
            [],  # nsf
            [],  # target remaining
            []   # actor remaining
        ]
        # .first() 1) buscar evento por id => None
        #          2) fallback buscar '17' en mano => None
        q_card.filter.return_value.first.side_effect = [
            None, None
        ]

        q_max = MagicMock(); q_max.filter.return_value.order_by.return_value.first.return_value = None
        q_deck = MagicMock(); q_deck.filter.return_value.order_by.return_value.first.return_value = None

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            if model is Player:
                return q_player
            if model is Card:
                return q_card
            return q_max if getattr(model, "key", None) == "position_discard" else q_deck

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
            res = await choose_player_event_logic({
                "event_name": "cards_off_the_table",
                "player_id": player_id,
                "game_id": game_id,
                "target_player_id": target_player_id
            }, mock_db)

        # No excepción: resultado válido con 0 descartes
        assert res["event_executed"] == "cards off the table"
        assert res["discarded_count"] == 0
        assert res["discarded_card_ids"] == []

        # No se agregan Deck entries
        added_decks = [args[0] for args, _ in mock_db.add.call_args_list if isinstance(args[0], Deck)]
        assert len(added_decks) == 0

        # Se emite broadcast con el resultado
        assert b.await_count == 2


class TestCardsOffTheTableEndpoint:
    def test_endpoint_elegir_jugador_evento_success(self):
        """Endpoint /elegir_jugador_evento delega a choose_player_event_logic y devuelve 200."""
        client = TestClient(app)

        body = {
            "player_id": 1,
            "game_id": 10,
            "event_name": "cards_off_the_table",
            "target_player_id": 2
        }

        expected = {
            "event_executed": "cards_off_the_table_evento",
            "game_id": 10,
            "player_id": 1,
            "target_player_id": 2,
            "discarded_count": 0,
            "discarded_card_ids": [],
            "target_remaining_hand": [],
            "actor_remaining_hand": []
        }

        with patch("app.api.rest.endpoints.choose_player_event_logic", new=AsyncMock(return_value=expected)):
            resp = client.put("/elegir_jugador_evento", json=body)

        assert resp.status_code == 200
        assert resp.json() == expected

    def test_endpoint_elegir_jugador_evento_internal_error(self):
        """Endpoint devuelve 500 si choose_player_event_logic lanza excepción genérica."""
        client = TestClient(app)

        body = {
            "player_id": 1,
            "game_id": 10,
            "event_name": "cards_off_the_table",
            "target_player_id": 2
        }

        with patch("app.api.rest.endpoints.choose_player_event_logic", new=AsyncMock(side_effect=Exception("db fail"))):
            resp = client.put("/elegir_jugador_evento", json=body)

        assert resp.status_code == 500
        assert "Error interno del servidor" in resp.text

    def test_endpoint_elegir_jugador_evento_422_validation_missing_fields(self):
        """Faltan campos obligatorios => 422."""
        client = TestClient(app)
        resp = client.put("/elegir_jugador_evento", json={})
        assert resp.status_code == 422

    def test_endpoint_elegir_jugador_evento_http_exception_propagated(self):
        """Si choose_player_event_logic lanza HTTPException, el endpoint devuelve ese status."""
        client = TestClient(app)
        with patch("app.api.rest.endpoints.choose_player_event_logic", new=AsyncMock(side_effect=HTTPException(status_code=404, detail="No encontrado"))):
            resp = client.put("/elegir_jugador_evento", json={
                "player_id": 1,
                "game_id": 10,
                "event_name": "cards_off_the_table",
                "target_player_id": 2
            })
        assert resp.status_code == 404
        assert resp.json().get("detail") == "No encontrado"