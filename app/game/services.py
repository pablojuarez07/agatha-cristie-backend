from typing import List, Optional
from app.models import Deck, Game, Card, Secret, Player
from app.schemas import CardBase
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
                       Card.discarded.is_not(True),
                       Card.description != "2",
                       Card.description != "16")
                .order_by(func.random())
                .limit(amount)
                .subquery()
        )

        stolen_cards = self._db.execute(
                       select(Card)
                       .where(Card.card_id.in_(select(subq.c.card_id)))
        ).scalars().all()

        for card in stolen_cards:
            card.player_id = jugador_id
        
        # Asignar una carta "not so fast" (description == "16") si hay disponible
        not_so_fast_card = self._db.execute(
            select(Card)
            .where(
                Card.game_id == partida_id,
                Card.player_id.is_(None),
                Card.discarded.is_not(True),
                Card.description == "16"
            )
            .limit(1)
        ).scalar_one_or_none()

        if not_so_fast_card:
            not_so_fast_card.player_id = jugador_id
            stolen_cards.append(not_so_fast_card)

        self._db.commit()

        return stolen_cards
    
    def give_secrets(self, 
                    partida_id: int, 
                    jugador_id: int,
                    amount: int) -> Optional[Secret]:
        # sacar amount?
        
        player_count = self._db.execute(
            select(func.count(Player.player_id))
            .where(Player.game_id == partida_id)
        ).scalar()
        
        need_complice = player_count >= 5
        
        # busca al asesino
        assigned_murderer = self._db.execute(
            select(Player)
            .where(Player.game_id == partida_id, Player.murderer == True)
        ).scalar_one_or_none()
        
        assigned_accomplice = self._db.execute(
            select(Player)
            .where(Player.game_id == partida_id, Player.accomplice == True)
        ).scalar_one_or_none()
        
        # determina si el jugador es asesino o complice
        is_murderer = (assigned_murderer and assigned_murderer.player_id == jugador_id)
        is_complice = (assigned_accomplice and assigned_accomplice.player_id == jugador_id)
        
        """ NO VA CREO 
        # busca si hay complice existente si se necesita
        if need_complice and not is_murderer:
            exists_assigned_complice = self._db.execute(
                select(Secret)
                .where(Secret.game_id == partida_id,
                    Secret.player_id.is_not(None),
                    Secret.description.ilike("%complice%"))
            ).scalar_one_or_none()
            
            
            if not exists_assigned_complice:
                is_complice = True
        """
        
        assigned_secrets = []
        
        # Asignar secreto de asesino si corresponde
        if is_murderer:
            secreto_asesino = self._db.execute(
                select(Secret)
                .where(Secret.game_id == partida_id,
                    Secret.player_id.is_(None),
                    Secret.description.ilike("%3%"))
            ).scalar_one_or_none()
            
            if secreto_asesino:
                secreto_asesino.player_id = jugador_id
                assigned_secrets.append(secreto_asesino)
                amount -= 1
            else:
                raise Exception("No se encontró el secreto de asesino")
        
        # Asignar secreto de cómplice si corresponde
        if is_complice:
            secreto_complice = self._db.execute(
                select(Secret)
                .where(Secret.game_id == partida_id,
                    Secret.player_id.is_(None),
                    Secret.description.ilike("%4%"))
            ).scalar_one_or_none()
            
            if secreto_complice:
                secreto_complice.player_id = jugador_id
                assigned_secrets.append(secreto_complice)
                amount -= 1
            else:
                raise Exception("No se encontró el secreto de cómplice")

        # Asegura que los cambios anteriores se reflejen antes del próximo SELECT
        self._db.flush()

        # Asignar secretos restantes aleatoriamente (excluyendo especiales)
        if amount > 0:
            subq = (
                select(Secret.secret_id)
                .where(
                    Secret.game_id == partida_id,
                    Secret.player_id.is_(None),
                    ~Secret.description.ilike("%3%"),
                    ~Secret.description.ilike("%4%")
                )
                .order_by(func.random())
                .limit(amount)
                .subquery()
            )

            secretos_aleatorios = self._db.execute(
                select(Secret)
                .where(Secret.secret_id.in_(select(subq.c.secret_id)))
            ).scalars().all()

            for secreto in secretos_aleatorios:
                secreto.player_id = jugador_id
                assigned_secrets.append(secreto)

        # Fallback: si por cualquier razón faltan secretos para llegar a 3, intenta completar
        needed = 3 - len(assigned_secrets)
        if needed > 0:
            extra_subq = (
                select(Secret.secret_id)
                .where(
                    Secret.game_id == partida_id,
                    Secret.player_id.is_(None),
                    ~Secret.description.ilike("%3%"),
                    ~Secret.description.ilike("%4%")
                )
                .order_by(func.random())
                .limit(needed)
                .subquery()
            )
            extras = self._db.execute(
                select(Secret).where(Secret.secret_id.in_(select(extra_subq.c.secret_id)))
            ).scalars().all()
            for s in extras:
                s.player_id = jugador_id
                assigned_secrets.append(s)

        self._db.commit()
        return assigned_secrets

    def steal_cards(
        self,
        partida_id: int,
        jugador_id: int,
        stolen_cards: list[CardBase]) -> list[Card]:
        """
        Asigna las cartas (por card_id) al jugador y retorna TODA su mano actual.
        """
        if not stolen_cards:
            return []

        # Evitar IDs duplicados
        card_ids = list({c.card_id for c in stolen_cards})

        # Traer cartas disponibles de esa partida
        db_cards = (
            self._db.execute(
                select(Card).where(
                    Card.game_id == partida_id,
                    Card.card_id.in_(card_ids),
                    Card.discarded.is_(False),
                    Card.player_id.is_(None)
                )
            )
            .scalars()
            .all()
        )

        # Asignar al jugador
        for card in db_cards:
            card.player_id = jugador_id

        # Asegura visibilidad de cambios en la siguiente query
        self._db.flush()

        # Devolver la mano completa del jugador (no descartadas)
        hand = (
            self._db.execute(
                select(Card).where(
                    Card.game_id == partida_id,
                    Card.player_id == jugador_id,
                    Card.discarded.is_(False)
                )
            )
            .scalars()
            .all()
        )

        self._db.commit()
        return hand

    def remaining_cards(self, partida_id: int) -> int:
        """Devuelve cuántas cartas quedan en el mazo sin repartir y no descartadas."""
        remaining_count = self._db.execute(
            select(func.count()).select_from(Deck).where(
                Deck.game_id == partida_id,
                Deck.discarded.is_not(True),
                Deck.taken.is_not(True),
                Deck.draft.is_not(True),
                Deck.position_regular.is_not(None),
            )
        ).scalar_one()
        return remaining_count
