from typing import List, Dict, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.models import *
from app.schemas import CardBase
from app.api.websocket.manager import manager



class CardSelectionService:
    def __init__(self, db: Session):
        self._db = db

    async def get_available_cards_from_discard(
        self, 
        game_id: int, 
        limit: int = 5
    ) -> List[CardBase]:
        """
        Obtiene las primeras N cartas del mazo de descarte
        """
        discarded_cards = (
            self._db.query(Card)
            .join(Deck, Card.card_id == Deck.card_id)
            .filter(
                Deck.game_id == game_id,
                Deck.discarded == True,
                Deck.position_discard.isnot(None)
            )
            .order_by(Deck.position_discard.desc())
            .limit(limit)
            .all()
        )

        return [
            CardBase(
                card_id=card.card_id,
                game_id=card.game_id,
                player_id=card.player_id,
                card_type=card.card_type,
                description=card.description,
                discarded=card.discarded
            )
            for card in discarded_cards
        ]

    async def validate_card_selection(
        self,
        game_id: int,
        player_id: int,
        selected_card_id: int,
        available_cards: List[CardBase]
    ) -> Card:
        """
        Valida que la carta seleccionada esté entre las disponibles
        """
        # Verificar que el jugador existe
        player = self._db.query(Player).filter(
            Player.player_id == player_id,
            Player.game_id == game_id
        ).first()
        if not player:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Jugador no encontrado"
            )

        # Verificar que la carta seleccionada está en las disponibles
        selected_card = None
        for card_data in available_cards:
            if card_data.card_id == selected_card_id:
                # Obtener la entidad completa de la carta
                selected_card = self._db.query(Card).filter(
                    Card.card_id == selected_card_id,
                    Card.game_id == game_id
                ).first()
                break

        if not selected_card:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La carta seleccionada no está disponible"
            )

    
        MURDERER = 13
        ACCOMPLICE = 14

        if selected_card.card_type in [MURDERER, ACCOMPLICE]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No se puede seleccionar la carta de asesino o cómplice"
            )
        
        return selected_card

    async def select_card_from_available(
        self,
        game_id: int,
        player_id: int,
        selected_card_id: int,
        available_cards: List[CardBase],
        event_name: str = "card_selection"
    ) -> Dict:
        """
        Procesa la selección de una carta desde las disponibles
        """
        selected_card = await self.validate_card_selection(
            game_id, player_id, selected_card_id, available_cards
        )

        # Remover la carta del mazo de descarte
        deck_row = (
            self._db.query(Deck)
            .filter(
                Deck.game_id == game_id,
                Deck.card_id == selected_card_id,
                Deck.discarded == True
            )
            .first()
        )

        if deck_row:
            deck_row.discarded = False
            deck_row.position_discard = None
            deck_row.taken = True

        # Agregar la carta a la mano del jugador
        selected_card.player_id = player_id
        selected_card.discarded = False

        self._db.commit()

        # Obtener información actualizada
        player = self._db.query(Player).get(player_id)
        updated_hand = await self._get_player_hand(game_id, player_id)
        updated_discarded = await self.get_available_cards_from_discard(game_id, limit=10)

        # Convertir objetos CardBase a diccionarios para el WebSocket
        updated_hand_dicts = [card.dict() for card in updated_hand]
        updated_discarded_dicts = [card.dict() for card in updated_discarded]
        selected_card_dict = CardBase(
            card_id=selected_card.card_id,
            game_id=selected_card.game_id,
            player_id=selected_card.player_id,
            card_type=selected_card.card_type,
            description=selected_card.description,
            discarded=selected_card.discarded
        ).dict()

        # Preparar respuesta
        result = {
            "message": f"Carta seleccionada exitosamente en {event_name}",
            "event_executed": event_name,
            "game_id": game_id,
            "player_id": player_id,
            "selected_card": selected_card_dict,
            "remaining_hand": updated_hand_dicts,
            "discarded_cards": updated_discarded_dicts
        }

        # Broadcast del resultado - usar los diccionarios
        discarded_cards = (
                self._db.query(Card)
                .join(Deck, Card.card_id == Deck.card_id)
                .filter(
                    Deck.game_id == game_id,
                    Deck.discarded == True,
                    Deck.position_discard.isnot(None)
                )
                .order_by(Deck.position_discard.asc())
                .all()
            )
            
        discarded_cards_serializable = [
            {
                "card_id": card.card_id,
                "game_id": card.game_id,
                "card_type": card.card_type,
                "description": card.description
            }
            for card in discarded_cards
        ]
            
        game = self._db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = None
        self._db.commit()
        
        await manager.broadcast({
                "titulo": "jugador_descarta",
                "datos": {
                    "player_id": player_id,
                    "game_id": game_id,
                    "discarded_cards": discarded_cards_serializable,
                    "remaining_hand": updated_hand_dicts,
                }
            }, str(game_id))

        """
        "titulo": "accion_evento",
        "datos": {
            "message": f"Jugador {player.name} ha tomado una carta del mazo de descarte",
            "game_id": game_id,
            "event_executed": event_name,
            "actor_player_id": player_id,
            "target_player_id": None,
            "selected_card": selected_card_dict,
            "discarded_count": len(updated_discarded_dicts),
            "discarded_cards": updated_discarded_dicts,
            "actor_remaining_hand": updated_hand_dicts,
            "target_remaining_hand": None
        }
        """
        return result

    async def _get_player_hand(self, game_id: int, player_id: int) -> List[CardBase]:
        """
        Obtiene la mano actual del jugador
        """
        player_cards = self._db.query(Card).filter(
            Card.player_id == player_id,
            Card.game_id == game_id,
            Card.discarded == False
        ).all()
        
        return [
            CardBase(
                card_id=card.card_id,
                game_id=card.game_id,
                player_id=card.player_id,
                card_type=card.card_type,
                description=card.description,
                discarded=card.discarded
            )
            for card in player_cards
        ]

    async def prepare_card_selection(
        self,
        game_id: int,
        player_id: int,
        event_name: str,
        limit: int = 5,
        custom_message: Optional[str] = None,
        event_card_id: Optional[int] = None,
    ) -> Dict:
        """
        Prepara la selección de cartas y envía el WebSocket
        """
        available_cards = await self.get_available_cards_from_discard(game_id, limit)

        if not available_cards:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No hay cartas disponibles para seleccionar"
            )

        message = custom_message or f"{event_name}: Usar endpoint /elegir_carta, selecciona una carta del mazo de descarte"

        # Convertir a diccionarios para el WebSocket
        available_cards_dicts = [card.dict() for card in available_cards]

        game = self._db.query(Game).filter(Game.game_id == game_id).first()
        game.event_active = event_name
        self._db.commit()

        await manager.broadcast({
            "titulo": "elegir_cartas",
            "datos": {
                "game_id": game_id,
                "event_name": event_name,
                "player_id": player_id,
                "available_cards": available_cards_dicts,  # Usar diccionarios
                "event_card_id": event_card_id
            }
        }, str(game_id))

        return {
            "message": message,
            "player_id": player_id,
            "available_cards": available_cards_dicts,  # Devolver diccionarios también
            "action_required": True,
            "action_type": "select_discarded_card",
            "event_name": event_name,
            "game_id": game_id,
            "event_card_id": event_card_id
        }
        

    async def select_card_for_trade_or_folly(
        self,
        game_id: int,
        player_id: int,
        selected_card_id: int,
        event_name: str,
        event_card_id: int,
        to_player_id: Optional[int] = None
    ) -> Dict:
        """
        Selecciona una carta de la mano del jugador para ser enviada en:
        - card_trade
        - dead_card_folly

        No mueve la carta. Solo valida y anuncia la selección por WebSocket.
        El movimiento real se realiza con el endpoint /enviar_carta.
        """
 
        # Validar jugador y carta en mano
        player = self._db.query(Player).filter(
            Player.player_id == player_id,
            Player.game_id == game_id
        ).first()
        if not player:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jugador no encontrado")

        card = self._db.query(Card).filter(
            Card.card_id == selected_card_id,
            Card.game_id == game_id,
            Card.player_id == player_id,
            Card.discarded.is_(False)
        ).first()
        if not card:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carta no válida para seleccionar")

        # No bloquear por tipo: si es devious, se maneja en enviar_carta (no se agrega al receptor)
        selected_card_dict = {
            "card_id": card.card_id,
            "game_id": card.game_id,
            "player_id": card.player_id,
            "card_type": card.card_type,
            "description": card.description,
            "discarded": card.discarded
        }

        # Mano actualizada (solo para mostrar; no modificamos dueño aún)
        updated_hand = await self._get_player_hand(game_id, player_id)
        updated_hand_dicts = [c.dict() for c in updated_hand]

        # Anunciar selección al front: siguiente paso es /enviar_carta
        await manager.broadcast({
            "titulo": "enviar_carta", # TENGO QUE VER BIEN ESTO
            "datos": {
                "game_id": game_id,
                "event_name": event_name,
                "player_id": player_id,
                "to_player_id": to_player_id,
                "selected_card": selected_card_dict,
                "event_card_id": event_card_id,
                "remaining_hand": updated_hand_dicts
            }
        }, str(game_id))

        return {
            "message": "enviar_carta",
            "event_executed": f"{event_name}_select_card",
            "game_id": game_id,
            "player_id": player_id,
            "to_player_id": to_player_id,
            "selected_card": selected_card_dict,
            "remaining_hand": updated_hand_dicts,
            "discarded_cards": []
        }
        
    async def _get_player_hand_dicts(self, game_id: int, player_id: int) -> List[Dict]:
        hand = await self._get_player_hand(game_id, player_id)
        return [c.dict() for c in hand]

    async def prepare_hand_selection_for_trade(
        self, game_id: int, actor_id: int, target_id: int, event_card_id: int
    ) -> Dict:
        """
        Prepara y emite por WS las manos de ambos jugadores para Card Trade.
        """
        actor_hand = await self._get_player_hand_dicts(game_id, actor_id)
        target_hand = await self._get_player_hand_dicts(game_id, target_id)
        # Excluir la carta de evento de las manos mostradas
        actor_hand = [c for c in actor_hand if c["card_id"] != event_card_id]
        target_hand = [c for c in target_hand if c["card_id"] != event_card_id]
        pairs = [
            {"from_player_id": actor_id, "to_player_id": target_id},
            {"from_player_id": target_id, "to_player_id": actor_id}
        ]
        await manager.broadcast({
            "titulo": "elegir_cartas",
            "datos": {
                "game_id": game_id,
                "event_name": "card_trade",
                "event_card_id": event_card_id,
                "pairs": pairs,
                "players_choices": [
                    {"player_id": actor_id, "to_player_id": target_id, "hand": actor_hand},
                    {"player_id": target_id, "to_player_id": actor_id, "hand": target_hand},
                ]
            }
        }, str(game_id))
        return {"game_id": game_id, "event_name": "card_trade", "pairs": pairs}

    async def prepare_hand_selection_for_folly(
        self, game_id: int, pairs: List[Dict], event_card_id: int, direction: str
    ) -> Dict:
        """
        Prepara y emite por WS las manos de todos los jugadores para Dead Card Folly.
        pairs: lista de {"from_player_id", "to_player_id"} en orden de turnos y dirección.
        """
        # Unificar por from_player_id para no repetir
        unique = {}
        for p in pairs:
            unique[p["from_player_id"]] = p["to_player_id"]
        players_choices = []
        for from_pid, to_pid in unique.items():
            hand = await self._get_player_hand_dicts(game_id, from_pid)
            players_choices.append({"player_id": from_pid, "to_player_id": to_pid, "hand": hand})

        await manager.broadcast({
            "titulo": "elegir_cartas",
            "datos": {
                "game_id": game_id,
                "event_name": "dead_card_folly",
                "event_card_id": event_card_id,
                "direction": direction,
                "pairs": pairs,
                "players_choices": players_choices
            }
        }, str(game_id))
        return {"game_id": game_id, "event_name": "dead_card_folly", "pairs": pairs, "direction": direction}

        
