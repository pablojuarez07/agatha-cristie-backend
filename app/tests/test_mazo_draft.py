import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import date

from app.crud import init_game_logic, get_game_started_logic
from app.models import Game, Player, Deck, Card


def _make_card(card_id: int, desc: str, ctype: str = "normal"):
    c = MagicMock(spec=Card)
    c.card_id = card_id
    c.description = desc
    c.card_type = ctype
    c.game_id = 1
    c.player_id = None
    c.discarded = False
    return c

def _make_deck(position_regular: int | None, position_draft: int | None = None):
    d = MagicMock(spec=Deck)
    d.game_id = 1
    d.card_id = None
    d.position_regular = position_regular
    d.position_draft = position_draft
    d.discarded = False
    d.taken = False
    d.draft = bool(position_draft)
    return d


class TestMazoDraftLogic:
    @pytest.mark.asyncio
    async def test_init_game_logic_crea_draft_desde_regular(self):
        # Mock DB y objetos base
        mock_db = MagicMock()
        mock_game = MagicMock(spec=Game)
        mock_game.game_id = 1
        mock_game.state = "waiting"
        mock_game.turn_player_id = None
        mock_game.host_id = 1
        # Necesario para pasar la validación de jugadores mínimos
        mock_game.min_players = 2
        mock_game.max_players = 6

        # Jugadores mínimos para iniciar (4)
        players = []
        for i in range(1, 5):
            p = MagicMock(spec=Player)
            p.player_id = i
            p.game_id = 1
            p.name = f"P{i}"
            p.avatar = f"a{i}.png"
            p.birthday = date(2000, i, 1)
            p.murderer = False
            p.accomplice = False
            players.append(p)

        # Deck y Cards (4 en regular, usará 1..3 para draft)
        c1, c2, c3, c4 = _make_card(101, "C1"), _make_card(102, "C2"), _make_card(103, "C3"), _make_card(104, "C4")
        d1, d2, d3, d4 = _make_deck(1), _make_deck(2), _make_deck(3), _make_deck(4)
        d1.card_id, d2.card_id, d3.card_id, d4.card_id = c1.card_id, c2.card_id, c3.card_id, c4.card_id

        # Query mocks específicos por modelo
        query_game = MagicMock()
        query_game.filter.return_value.first.return_value = mock_game

        query_player = MagicMock()
        query_player.filter.return_value.all.return_value = players
        query_player.filter.return_value.count.return_value = 4

        query_deck_for_draft = MagicMock()
        # Select primeras 3 por position_regular
        query_deck_for_draft.join.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
            (d1, c1), (d2, c2), (d3, c3)
        ]

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return query_game
            if model is Player:
                return query_player
            if model is Deck:
                return query_deck_for_draft
            if model is Card:
                q = MagicMock()
                # Devolver cartas regulares para que len(regular_cards) > 0
                q.filter.return_value.all.return_value = [c1, c2, c3, c4]
                return q
            return MagicMock()

        mock_db.query.side_effect = query_side_effect

        # Parches de funciones auxiliares y broadcast
        with patch("app.crud.create_deck_for_game"), \
             patch("app.crud.create_secrets_for_game"), \
             patch("app.crud.deal_cards_logic"), \
             patch("app.crud.manager.broadcast", new_callable=AsyncMock), \
             patch("random.choice", return_value=players[0]):
            # Act
            res = await init_game_logic(1, mock_db)

        # Assert: commit llamado
        assert mock_db.commit.called

        # Las 3 primeras deben ser marcadas como draft con posición 1..3 y sin position_regular
        assert d1.draft is True and d1.position_draft == 1 and d1.position_regular is None and d1.discarded is False and d1.taken is False
        assert d2.draft is True and d2.position_draft == 2 and d2.position_regular is None and d2.discarded is False and d2.taken is False
        assert d3.draft is True and d3.position_draft == 3 and d3.position_regular is None and d3.discarded is False and d3.taken is False
        # La cuarta queda intacta en el mazo regular
        assert d4.position_regular == 4 and not d4.draft

        # Respuesta mínima OK
        assert isinstance(res, dict) and res.get("game_id") == 1

    def test_get_game_started_logic_devuelve_draft_ordenado(self):
        mock_db = MagicMock()

        # Game en progreso
        mock_game = MagicMock(spec=Game)
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = 2
        mock_game.host_id = 1

        # Players sin relevancia para este test
        players = []

        # Draft ya creado: 3 cartas con position_draft 1..3
        c1, c2, c3 = _make_card(201, "D1"), _make_card(202, "D2"), _make_card(203, "D3")
        d1, d2, d3 = _make_deck(None, 1), _make_deck(None, 2), _make_deck(None, 3)
        d1.card_id, d2.card_id, d3.card_id = c1.card_id, c2.card_id, c3.card_id

        # Mocks de queries
        query_game = MagicMock()
        query_game.filter.return_value.first.return_value = mock_game

        query_player = MagicMock()
        query_player.filter.return_value.all.return_value = players

        query_draft = MagicMock()
        query_draft.join.return_value.filter.return_value.order_by.return_value.all.return_value = [
            (d1, c1), (d2, c2), (d3, c3)
        ]

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return query_game
            if model is Player:
                return query_player
            if model is Deck:
                return query_draft
            if model is Card:
                # podría consultarse cards/hand; devolver vacío
                q = MagicMock()
                q.filter.return_value.all.return_value = []
                return q
            if model.__class__.__name__ == "Secret":
                q = MagicMock()
                q.filter.return_value.all.return_value = []
                return q
            return MagicMock()

        mock_db.query.side_effect = query_side_effect

        # Parches de servicios auxiliares
        with patch("app.crud.GameService") as mock_gs, \
             patch("app.crud.get_turn_order", return_value=[1, 2, 3]):
            mock_gs.return_value.remaining_cards.return_value = 42

            res = get_game_started_logic(1, mock_db)

        # Assert
        assert "draft_cards" in res
        draft = res["draft_cards"]
        assert isinstance(draft, list) and len(draft) == 3
        # Orden por position_draft
        assert [d["card_id"] for d in draft] == [201, 202, 203]
        # Campos mínimos
        assert set(draft[0].keys()) == {"card_id", "description", "card_type"}

    def test_get_game_started_logic_sin_draft_devuelve_lista_vacia(self):
        mock_db = MagicMock()

        mock_game = MagicMock(spec=Game)
        mock_game.game_id = 1
        mock_game.state = "in_progress"
        mock_game.turn_player_id = None
        mock_game.host_id = 1

        query_game = MagicMock()
        query_game.filter.return_value.first.return_value = mock_game

        query_player = MagicMock()
        query_player.filter.return_value.all.return_value = []

        query_draft = MagicMock()
        query_draft.join.return_value.filter.return_value.order_by.return_value.all.return_value = []

        def query_side_effect(model, *args, **kwargs):
            if model is Game:
                return query_game
            if model is Player:
                return query_player
            if model is Deck:
                return query_draft
            # Cards / Secrets vacíos
            q = MagicMock()
            q.filter.return_value.all.return_value = []
            return q

        mock_db.query.side_effect = query_side_effect

        with patch("app.crud.GameService") as mock_gs, \
             patch("app.crud.get_turn_order", return_value=[]):
            mock_gs.return_value.remaining_cards.return_value = 0

            res = get_game_started_logic(1, mock_db)

        assert res.get("draft_cards") == []