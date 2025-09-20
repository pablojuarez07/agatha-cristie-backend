from typing import List, Optional
from app.models import Game
from app.player.services import PlayerService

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
                         amount: int) 
                         -> Int:

        # hacemos la transación atomica de cartas
        subq = (
            select(Card.id)
            .where(Card.partida_id == partida_id,
                   Card.player_id.is_(None), 
                   Card.discarded.is_not(True))
            .order_by(func.random())
            .limit(amount)
            .subquery()
        )

        stmt = (
            update(Card)
            .where(Card.id.in_(select(subq.c.id)))
            .values(player_id=jugador_id)
        )

        self._db.execute(stmt)
        

        # contar cuantas cartas nos quedan
        remaining_stmt = select(func.count()).select_from(Card).where(
            Card.partida_id == partida_id,
            Card.player_id.is_(None),
            Card.discarded.is_not(True)
        )

        result = self._db.execute(remaining_stmt)
        remaining_count = result.scalar_one()  # devuelve un int

        
        self._db.commit() 

        return remaining_count
