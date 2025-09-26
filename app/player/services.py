from typing import List, Optional
from app.models import Player, Card


class PlayerService:
    def __init__(self, db):
        self._db = db
        self._game_services = GameService(db)

    def player_hand_count(self, partida_id: int, jugador_id: int) -> int:
        """
        Devuelve la cantidad de cartas que tiene un jugador en una partida.
        Solo cuenta las cartas que no fueron descartadas.
        """
        count = self._db.execute(
            select(func.count()).select_from(Card).where(
                Card.partida_id == partida_id,
                Card.player_id == jugador_id,
                Card.discarded.is_(False)
            )
        ).scalar_one()

        return count

    
