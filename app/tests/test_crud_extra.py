import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from fastapi import HTTPException

from app.crud import (
    get_all_games_logic,
    create_deck_for_game,
    create_secrets_for_game,
    get_player_hand_logic,
    play_card_logic,
    discard_cards_logic,
    next_turn_logic,
    get_game_started_logic,
    robar_logic,
    get_turn_order,
)
from app.models import Game, Player, Card, Deck, Turn


class TestCrudExtras:

    def test_get_all_games_logic_devuelve_lista_y_cierra_db(self):
        mock_db = MagicMock()

        # Games "waiting"
        g1 = MagicMock(spec=Game); g1.game_id = 1; g1.state = "waiting"; g1.max_players = 6; g1.min_players = 2; g1.host_id = 10
        g2 = MagicMock(spec=Game); g2.game_id = 2; g2.state = "waiting"; g2.max_players = 5; g2.min_players = 2; g2.host_id = 20

        q_game = MagicMock()
        q_game.filter.return_value.all.return_value = [g1, g2]

        q_player = MagicMock()
        # count por cada game
        def count_side_effect():
            return 3
        q_player.filter.return_value.count.side_effect = lambda: count_side_effect()

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            if model is Player:
                return q_player
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        res = get_all_games_logic(mock_db)
        assert isinstance(res, list) and len(res) == 2
        assert res[0]["game_id"] == 1 and res[0]["cant_players"] == 3
        assert res[1]["game_id"] == 2 and res[1]["cant_players"] == 3
        # finally: db.close()
        assert mock_db.close.called

    def test_create_deck_for_game_idempotente_no_agrega(self):
        mock_db = MagicMock()

        q = MagicMock()
        # Ya existe al menos 1 carta => retorna temprano
        q.filter.return_value.limit.return_value.first.return_value = True
        mock_db.query.return_value = q

        create_deck_for_game(1, mock_db)
        mock_db.add_all.assert_not_called()
        mock_db.commit.assert_not_called()

    def test_create_deck_for_game_crea_mazo_completo(self):
        mock_db = MagicMock()

        q = MagicMock()
        # No hay cartas aún
        q.filter.return_value.limit.return_value.first.return_value = None
        mock_db.query.return_value = q

        captured = {}
        def capture_add_all(items):
            captured["items"] = items
        mock_db.add_all.side_effect = capture_add_all

        create_deck_for_game(99, mock_db)

        assert "items" in captured
        cards = captured["items"]
        # 25 + 22 + 4 + 10 + 1 = 62
        assert len(cards) == 62
        # Al menos una murderer_escapes
        assert sum(1 for c in cards if c.card_type == "murderer_escapes") == 1
        mock_db.commit.assert_called()

    @pytest.mark.parametrize("player_count,expected_len", [
        (2, 6),   # 1×"3" + 5×"6"
        (5, 15),  # 1×"3" + 13×"6" + 1×"4"
        (6, 18),  # 1×"3" + 16×"6" + 1×"4"
    ])
    def test_create_secrets_for_game_cantidades_por_jugadores(self, player_count, expected_len):
        mock_db = MagicMock()

        q = MagicMock()
        q.filter.return_value.count.return_value = player_count
        def query_side_effect(model, *args, **kwargs):
            if model is Player:
                return q
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        captured = {}
        def capture_add_all(items):
            captured["items"] = items
        mock_db.add_all.side_effect = capture_add_all

        create_secrets_for_game(7, mock_db)

        assert "items" in captured
        secrets = captured["items"]
        assert len(secrets) == expected_len
        mock_db.commit.assert_called()

    def test_get_player_hand_logic_devuelve_mano_y_descartes(self):
        mock_db = MagicMock()
        # Mano
        c1 = MagicMock(spec=Card); c1.card_id=1; c1.game_id=1; c1.player_id=10; c1.card_type="detective"; c1.description="14"; c1.discarded=False
        c2 = MagicMock(spec=Card); c2.card_id=2; c2.game_id=1; c2.player_id=10; c2.card_type="event"; c2.description="17"; c2.discarded=False

        # Descargas (ordenadas por Deck.position_discard asc)
        cd1 = MagicMock(spec=Card); cd1.card_id=11; cd1.game_id=1; cd1.player_id=None; cd1.card_type="event"; cd1.description="20"; cd1.discarded=True
        cd2 = MagicMock(spec=Card); cd2.card_id=12; cd2.game_id=1; cd2.player_id=None; cd2.card_type="event"; cd2.description="22"; cd2.discarded=True

        # query(Card) para la mano
        q_hand = MagicMock()
        q_hand.filter.return_value.all.return_value = [c1, c2]

        # query(Card).join(Deck, ...) para descartes
        q_disc = MagicMock()
        q_disc.join.return_value.filter.return_value.order_by.return_value.all.return_value = [cd1, cd2]

        def query_side_effect(model, *args, **kwargs):
            if model is Card:
                # Distinguir por si llaman join(...) o filter(...)
                proxy = MagicMock()
                proxy.filter.return_value.all.return_value = [c1, c2]
                proxy.join.return_value = q_disc.join.return_value
                return proxy
            if model is Deck:
                return MagicMock()
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        res = get_player_hand_logic(10, 1, mock_db)
        assert res["player_id"] == 10 and res["game_id"] == 1
        assert len(res["hand"]) == 2 and res["hand"][0]["card_id"] == 1
        assert len(res["discarded_cards"]) == 2 and res["discarded_cards"][0]["card_id"] == 11

    @pytest.mark.asyncio
    async def test_play_card_logic_evento_exitoso_descarta_en_deck(self):
        mock_db = MagicMock()
        player_id = 5; game_id = 3; card_id = 77

        # Card existente en mano del jugador, descripción "17" => mapea a play_cards_off_the_table
        card = MagicMock(spec=Card)
        card.card_id = card_id; card.player_id = player_id; card.game_id = game_id
        card.discarded = False; card.description = "17"

        q_card = MagicMock()
        q_card.filter.return_value.first.return_value = card

        game = MagicMock(spec=Game)
        game.turn_player_id = player_id
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = game

        # Max position_discard = None -> next_pos = 1
        q_max = MagicMock()
        q_max.filter.return_value.order_by.return_value.first.return_value = None

        def query_side_effect(model, *args, **kwargs):
            if model is Card:
                return q_card
            if model is Game:
                return q_game
            # Incluye casos como db.query(Deck.position_discard)
            return q_max
        mock_db.query.side_effect = query_side_effect

        added = {}
        def capture_add(obj):
            added["obj"] = obj
        mock_db.add.side_effect = capture_add

        with patch("app.crud.play_cards_off_the_table", new=AsyncMock(return_value={"event_name": "cards_off_the_table", "message": "ok"})):
            res = await play_card_logic({"player_id": player_id, "game_id": game_id, "card_id": card_id}, mock_db)

        assert res["event_executed"] == "cards_off_the_table"
        assert "obj" in added and isinstance(added["obj"], Deck)
        assert added["obj"].discarded is True and added["obj"].position_discard == 1
        mock_db.commit.assert_called()

    @pytest.mark.asyncio
    async def test_play_card_logic_evento_desconocido_404(self):
        mock_db = MagicMock()
        player_id = 2; game_id = 4; card_id = 88

        # Card con descripción no mapeada
        card = MagicMock(spec=Card)
        card.card_id = card_id; card.player_id = player_id; card.game_id = game_id
        card.discarded = False; card.description = "999"

        q_card = MagicMock()
        q_card.filter.return_value.first.return_value = card

        game = MagicMock(spec=Game); game.turn_player_id = player_id
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = game

        def query_side_effect(model, *args, **kwargs):
            if model is Card:
                return q_card
            if model is Game:
                return q_game
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        with pytest.raises(HTTPException) as exc:
            await play_card_logic({"player_id": player_id, "game_id": game_id, "card_id": card_id}, mock_db)
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_next_turn_logic_exitoso(self):
        mock_db = MagicMock()
        game = MagicMock(spec=Game)
        game.game_id = 1
        game.turn_player_id = 2

        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = game
        mock_db.query.return_value = q_game

        with patch("app.crud.get_turn_order", return_value=[2, 3, 5]), \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_b:
            res = await next_turn_logic(1, mock_db)

        assert res["game_id"] == 1 and res["new_turn_player_id"] == 3
        assert game.turn_player_id == 3
        assert mock_db.commit.called
        mock_b.assert_awaited()

    @pytest.mark.asyncio
    async def test_next_turn_logic_sin_juego_404(self):
        mock_db = MagicMock()
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = None
        mock_db.query.return_value = q_game

        with pytest.raises(HTTPException) as exc:
            await next_turn_logic(999, mock_db)
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_next_turn_logic_sin_orden_400(self):
        mock_db = MagicMock()
        game = MagicMock(spec=Game); game.game_id = 7; game.turn_player_id = 1
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
        mock_db.query.return_value = q_game

        with patch("app.crud.get_turn_order", return_value=[]):
            with pytest.raises(HTTPException) as exc:
                await next_turn_logic(7, mock_db)
        assert exc.value.status_code == 400

    @pytest.mark.asyncio
    async def test_next_turn_logic_jugador_no_en_orden(self):
        mock_db = MagicMock()
        game = MagicMock(spec=Game); game.game_id = 3; game.turn_player_id = 99
        q_game = MagicMock(); q_game.filter.return_value.first.return_value = game
        mock_db.query.return_value = q_game

        with patch("app.crud.get_turn_order", return_value=[10, 11, 12]), \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock):
            res = await next_turn_logic(3, mock_db)
        # idx no encontrado => arranca en 0, next es 11
        assert res["new_turn_player_id"] == 11

    @pytest.mark.asyncio
    async def test_discard_cards_logic_exitoso(self):
        mock_db = MagicMock()
        player_id = 1; game_id = 5

        # Player existe
        player = MagicMock(spec=Player); player.player_id = player_id; player.game_id = game_id
        q_player = MagicMock(); q_player.filter.return_value.first.return_value = player

        # Cartas válidas en mano
        c1 = MagicMock(spec=Card); c1.card_id = 101; c1.player_id = player_id; c1.game_id = game_id; c1.discarded = False; c1.card_type="event"; c1.description="17"
        c2 = MagicMock(spec=Card); c2.card_id = 102; c2.player_id = player_id; c2.game_id = game_id; c2.discarded = False; c2.card_type="detective"; c2.description="14"
        q_cards = MagicMock()
        # Validación inicial de cartas a descartar
        q_cards.filter.return_value.all.return_value = [c1, c2]
        # Consulta final de descartes: db.query(Card).join(Deck, ...).filter(...).order_by(...).all()
        q_cards.join.return_value.filter.return_value.order_by.return_value.all.return_value = [c1, c2]

        # next_pos para descartes: None -> 1
        q_max = MagicMock(); q_max.filter.return_value.order_by.return_value.first.return_value = None

        # Filas existentes en Deck para c1 y c2
        d1 = MagicMock(spec=Deck); d1.discarded = False; d1.taken = True; d1.deck_id = 1
        d2 = MagicMock(spec=Deck); d2.discarded = False; d2.taken = True; d2.deck_id = 2
        q_deck = MagicMock()
        q_deck.filter.return_value.order_by.return_value.first.side_effect = [d1, d2]

        # Side effect por modelo
        def query_side_effect(model, *args, **kwargs):
            if model is Player:
                return q_player
            if model is Card:
                return q_cards
            # Distinguir Deck.position_discard vs Deck
            try:
                if model.key == Deck.position_discard.key:
                    return q_max
            except Exception:
                pass
            return q_deck
        mock_db.query.side_effect = query_side_effect

        mock_db.add.reset_mock()

        # Evitar consultar mano real; devolvemos mano vacía post-descartar
        with patch("app.crud.get_player_hand_logic", return_value={"hand": []}), \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock) as mock_b:
            res = await discard_cards_logic({"player_id": player_id, "game_id": game_id, "card_ids": [101, 102]}, mock_db)

        # No se crean nuevas filas, se actualizan las existentes
        mock_db.add.assert_not_called()
        assert d1.discarded is True and d1.taken is False and d1.position_regular is None and d1.position_discard == 1
        assert d2.discarded is True and d2.taken is False and d2.position_regular is None and d2.position_discard == 2
        # Cartas marcadas como descartadas y fuera de la mano
        assert c1.discarded is True and c1.player_id is None
        assert c2.discarded is True and c2.player_id is None
        # Broadcast ok
        mock_b.assert_awaited()
        assert "remaining_hand" in res and res["remaining_hand"] == []

    @pytest.mark.asyncio
    async def test_discard_cards_logic_jugador_no_existe(self):
        mock_db = MagicMock()
        q_player = MagicMock(); q_player.filter.return_value.first.return_value = None
        mock_db.query.return_value = q_player
        with pytest.raises(HTTPException) as exc:
            await discard_cards_logic({"player_id": 10, "game_id": 1, "card_ids": [1,2]}, mock_db)
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_discard_cards_logic_cartas_invalidas(self):
        mock_db = MagicMock()
        # Player existe
        player = MagicMock(spec=Player); player.player_id = 1; player.game_id = 9
        q_player = MagicMock(); q_player.filter.return_value.first.return_value = player
        # valid_cards devuelve menos que las pedidas
        q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [MagicMock(spec=Card)]

        def query_side_effect(model, *args, **kwargs):
            if model is Player:
                return q_player
            if model is Card:
                return q_cards
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        with pytest.raises(HTTPException) as exc:
            await discard_cards_logic({"player_id": 1, "game_id": 9, "card_ids": [1, 2]}, mock_db)
        assert exc.value.status_code == 400

    def test_get_all_games_logic_error_interno_500(self):
        mock_db = MagicMock()
        # Forzar excepción en el query
        mock_db.query.side_effect = Exception("db error")
        with pytest.raises(HTTPException) as exc:
            get_all_games_logic(mock_db)
        assert exc.value.status_code == 500
        # finally debe cerrar la conexión
        assert mock_db.close.called

    def test_get_game_started_logic_404_partida_no_existe(self):
        mock_db = MagicMock()
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = None
        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            return MagicMock()
        mock_db.query.side_effect = query_side_effect
        with pytest.raises(HTTPException) as exc:
            get_game_started_logic(123, mock_db)
        assert exc.value.status_code == 404

    def test_get_game_started_logic_400_partida_no_iniciada(self):
        mock_db = MagicMock()
        game = MagicMock(spec=Game)
        game.game_id = 1
        game.state = "waiting"
        q_game = MagicMock()
        q_game.filter.return_value.first.return_value = game
        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return q_game
            return MagicMock()
        mock_db.query.side_effect = query_side_effect
        with pytest.raises(HTTPException) as exc:
            get_game_started_logic(1, mock_db)
        assert exc.value.status_code == 400

    def test_get_game_started_logic_draft_exception_retorna_lista_vacia(self):
        mock_db = MagicMock()
        # Game en progreso
        game = MagicMock(spec=Game)
        game.game_id = 1
        game.state = "in_progress"
        game.turn_player_id = None
        game.host_id = 1

        q_game = MagicMock(); q_game.filter.return_value.first.return_value = game

        # Players vacíos
        q_players = MagicMock(); q_players.filter.return_value.all.return_value = []
        # Cartas y secretos vacíos
        q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = []
        q_secrets = MagicMock(); q_secrets.filter.return_value.all.return_value = []

        # Draft: provocar excepción dentro del try local
        class DraftQuery:
            def join(self, *args, **kwargs):
                raise Exception("fallo draft")
        draft_query = DraftQuery()

        def query_side_effect(*models, **kwargs):
            # models puede ser (Model,) o (Deck, Card)
            if len(models) == 1 and models[0] is Game:
                return q_game
            if len(models) == 1 and models[0] is Player:
                return q_players
            if len(models) == 1 and models[0] is Card:
                return q_cards
            if len(models) == 1 and getattr(models[0], "__name__", "") == "Secret":
                return q_secrets
            # (Deck, Card) => draft
            if len(models) == 2 and models[0] is Deck and models[1] is Card:
                return draft_query
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.GameService") as mock_gs, \
             patch("app.crud.get_turn_order", return_value=[]):
            mock_gs.return_value.remaining_cards.return_value = 7
            res = get_game_started_logic(1, mock_db)
        assert res["draft_cards"] == []
        assert res["remaining_cards"] == 7
        assert res["players"] == []

    @pytest.mark.asyncio
    async def test_discard_cards_logic_error_rollback_500(self):
        mock_db = MagicMock()
        player_id = 1; game_id = 5
        # Player válido
        player = MagicMock(spec=Player); player.player_id = player_id; player.game_id = game_id
        q_player = MagicMock(); q_player.filter.return_value.first.return_value = player
        # Cartas válidas
        c1 = MagicMock(spec=Card); c1.card_id = 1; c1.player_id = player_id; c1.game_id = game_id; c1.discarded = False
        q_cards = MagicMock(); q_cards.filter.return_value.all.return_value = [c1]
        # commit falla
        mock_db.commit.side_effect = Exception("commit fail")

        def query_side_effect(model, *args, **kwargs):
            if model is Player:
                return q_player
            if model is Card:
                return q_cards
            # Deck.position_discard
            proxy = MagicMock()
            proxy.filter.return_value.order_by.return_value.first.return_value = None
            return proxy
        mock_db.query.side_effect = query_side_effect

        with pytest.raises(HTTPException) as exc:
            await discard_cards_logic({"player_id": player_id, "game_id": game_id, "card_ids": [1]}, mock_db)
        assert exc.value.status_code == 500
        assert mock_db.rollback.called

    @pytest.mark.asyncio
    async def test_robar_logic_with_for_update_postgres(self):
        mock_db = MagicMock()
        # Simular dialecto no-sqlite para ejecutar with_for_update
        mock_db.bind = MagicMock()
        mock_db.bind.dialect = MagicMock()
        mock_db.bind.dialect.name = "postgresql"

        game_id = "10"; player_id = "20"

        # Query builder encadenable con with_for_update
        class QueryMock:
            def __init__(self):
                self.called_with_for_update = False
            def join(self, *a, **k): return self
            def filter(self, *a, **k): return self
            def order_by(self, *a, **k): return self
            def limit(self, *a, **k): return self
            def with_for_update(self, *a, **k):
                self.called_with_for_update = True
                return self
            def all(self):
                # 2 filas a robar
                d1 = MagicMock(spec=Deck); d1.taken = False; d1.position_regular = 1
                d2 = MagicMock(spec=Deck); d2.taken = False; d2.position_regular = 2
                c1 = MagicMock(spec=Card); c1.card_id=101; c1.player_id=None; c1.game_id=int(game_id); c1.discarded=False; c1.card_type="detective"; c1.description="14"
                c2 = MagicMock(spec=Card); c2.card_id=102; c2.player_id=None; c2.game_id=int(game_id); c2.discarded=False; c2.card_type="event"; c2.description="17"
                return [(d1, c1), (d2, c2)]
        q_deck_card = QueryMock()

        # query(Card) para mano final
        q_hand = MagicMock()
        def q_card_side_effect(*args, **kwargs):
            proxy = MagicMock()
            proxy.filter.return_value.all.return_value = [MagicMock(spec=Card), MagicMock(spec=Card)]
            return proxy

        def query_side_effect(*models, **kwargs):
            if len(models) == 2 and models[0] is Deck and models[1] is Card:
                return q_deck_card
            if len(models) == 1 and models[0] is Card:
                return q_card_side_effect()
            # Game en rama de finalización no se usa en este test
            return MagicMock()
        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.GameService") as mock_gs, \
             patch("app.crud.PlayerService") as mock_ps, \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock):
            mock_gs.return_value.remaining_cards.return_value = 10
            # amount = 6 - hand_count => 6 - 4 = 2
            mock_ps.return_value.player_hand_count.return_value = 4

            res = await robar_logic(game_id, player_id, mock_db)

        assert res["game_id"] == int(game_id)
        assert res["player_id"] == int(player_id)
        assert isinstance(res["new_player_hand"], list) and len(res["new_player_hand"]) == 2
        # Se llamó with_for_update porque no es sqlite
        assert q_deck_card.called_with_for_update is True

    def test_get_turn_order_basico(self):
        mock_db = MagicMock()
        t1 = MagicMock(spec=Turn); t1.player_id = 1
        t2 = MagicMock(spec=Turn); t2.player_id = 3
        q = MagicMock(); q.filter.return_value.order_by.return_value.all.return_value = [t1, t2]
        mock_db.query.return_value = q
        order = get_turn_order(99, mock_db)
        assert order == [1, 3]


class TestDiscardLogicUnit:
    @pytest.mark.asyncio
    async def test_discard_logic_exitosa(self):
        from app.crud import discard_cards_logic

        discard_data = {"player_id": 1, "game_id": 1, "card_ids": [1, 2]}

        mock_db = MagicMock()
        mock_player = MagicMock()
        mock_cards = [MagicMock(), MagicMock()]

        mock_db.query.return_value.filter.return_value.first.return_value = mock_player
        mock_db.query.return_value.filter.return_value.all.return_value = mock_cards

        # Mockea el manager.broadcast para evitar errores de serialización
        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            result = await discard_cards_logic(discard_data, mock_db)

        assert "player_id" in result and "game_id" in result
        assert "remaining_hand" in result