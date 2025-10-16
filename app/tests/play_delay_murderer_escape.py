# tests/test_crud_extra.py (correcciones)

class TestCrudExtras:
    
    @pytest.mark.asyncio
    async def test_play_card_logic_evento_exitoso_descarta_en_deck(self):
        mock_db = MagicMock()
        player_id = 5; game_id = 3; card_id = 77

        # Card existente en mano del jugador
        card = MagicMock(spec=Card)
        card.card_id = card_id; card.player_id = player_id; card.game_id = game_id
        card.discarded = False; card.description = "23"

        # Mock de cartas en descarte
        mock_discarded_card = MagicMock(spec=Card)
        mock_discarded_deck = MagicMock(spec=Deck)
        discarded_rows = [(mock_discarded_deck, mock_discarded_card)]

        # Mock de posición mínima
        mock_min_pos = MagicMock()
        mock_min_pos.__getitem__.return_value = 5

        # Mock de cartas existentes
        mock_existing_deck = MagicMock(spec=Deck)

        # Mock de fila en Deck para evento
        mock_event_deck = MagicMock(spec=Deck)

        query_count = 0
        def query_side_effect(model, *args, **kwargs):
            nonlocal query_count
            query_count += 1
            
            result = MagicMock()
            
            if query_count == 1:
                result.filter.return_value.first.return_value = card
            elif query_count == 2:
                result.filter.return_value.first.return_value = MagicMock(spec=Game, turn_player_id=player_id)
            elif query_count == 3:
                (result.join.return_value
                 .filter.return_value
                 .order_by.return_value
                 .limit.return_value
                 .all.return_value) = discarded_rows
            elif query_count == 4:
                result.filter.return_value.order_by.return_value.first.return_value = mock_min_pos
            elif query_count == 5:
                result.filter.return_value.all.return_value = [mock_existing_deck]
            elif query_count == 6:
                result.filter.return_value.first.return_value = mock_event_deck
            elif query_count == 7:
                result.filter.return_value.all.return_value = []
            elif query_count == 8:
                (result.join.return_value
                 .filter.return_value
                 .order_by.return_value
                 .all.return_value) = []
            elif query_count == 9:
                # Retornar número real, no MagicMock
                result.filter.return_value.count.return_value = 5
            else:
                result.filter.return_value.first.return_value = None
                
            return result

        mock_db.query.side_effect = query_side_effect

        # Ejecuta la lógica usando card_ids (lista)
        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            res = await play_card_logic({"player_id": player_id, "game_id": game_id, "card_ids": [card_id]}, mock_db)

        # Verificaciones
        assert res["event_executed"] == "delay_murderer_escape"
        assert "Delay The Murderer Escape" in res["message"]
        assert res["additional_data"]["moved_card_count"] == 1