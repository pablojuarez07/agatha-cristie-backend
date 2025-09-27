from typing import List, Optional
from app.models import Game, Card
from app.player.services import PlayerService
from sqlalchemy import select, func, update

"""
    hay que crear una organizacion para player 
    de la misma forma que esta
    manteniendo directorios  
"""

class GameService:
    def __init__(self, db):
        self._db = db
        self._player_service = PlayerService(db)

    def give_normal_card(self, 
                         partida_id: int, 
                         jugador_id: int,
                         amount: int) -> Optional[Card]:


        subq = (
                select(Card.card_id)
                .where(Card.game_id == partida_id,
                       Card.player_id.is_(None),
                       Card.discarded.is_not(True))
                .order_by(func.random())
                .limit(amount)
                .subquery()
        )

        stolen_cards = self._db.execute(
                       select(Card)
                       .where(Card.card_id.in_(select(subq.c.card_id)))
        ).scalars().all()

        for card in stolen_cards:
            if card.description == "Murderer Escapes":
                continue
            card.player_id = jugador_id

        self._db.commit()

        return stolen_cards



    def remaining_cards(self, partida_id: int) -> int:
        """Devuelve cuántas cartas quedan en el mazo sin repartir y no descartadas."""

        remaining_count = (
            self._db.execute(
                select(func.count()).select_from(Card).where(
                    Card.game_id == partida_id,
                    Card.player_id.is_(None),
                    Card.discarded.is_(False),
                )
            ).scalar_one()
        )
        return remaining_count
