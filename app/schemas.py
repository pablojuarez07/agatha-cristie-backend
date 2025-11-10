from enum import Enum
from datetime import date
from typing import List, Optional
from pydantic import BaseModel, model_validator
from typing import Literal

class GameStateBase(str, Enum):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"

class CardBase(BaseModel):
    model_config = {"from_attributes": True}
    
    card_id: int
    game_id: int
    player_id: Optional[int] = None
    card_type: str
    description: str
    discarded: bool = False

class SecretBase(BaseModel):
    secret_id: int
    game_id: int
    player_id: int
    card_type: str
    description: str

class PlayerBase(BaseModel):
    player_id: int = None
    game_id: int = None
    name: str
    birthday: Optional[date] = None
    avatar: str
    murderer: bool = False
    accomplice: bool = False
    social_disgrace: bool = False

class GameBase(BaseModel):
    game_id: int = None
    cant_players: int = None
    state: GameStateBase = None
    max_players: int
    min_players: int
    host_id: int = None
    turn_player_id: int = None
    
class CrearPartidaRequest(BaseModel):
    game: GameBase
    player: PlayerBase

class StolenDTO(BaseModel):
    message: str
    game_id: str
    player_id: str
    stolen_cards: List[CardBase]
    remaining: int

class DiscardRequest(BaseModel):
    player_id: int
    game_id: int
    card_ids: List[int]  # Lista de IDs de cartas a descartar

class PlayerHandResponse(BaseModel):
    player_id: int
    game_id: int
    hand: List[CardBase]  # Cartas actuales en la mano del jugador
    discarded_cards: List[CardBase] # Cartas que fueron descartadas
# Schemas para requests/responses

class LobbyPlayerInfo(BaseModel):
    player_id: int
    name: str
    avatar: str
    is_host: bool = False

class LobbyResponse(BaseModel):
    game_id: int
    state: str
    max_players: int
    min_players: int
    current_players: int
    host_id: Optional[int] = None
    players: List[LobbyPlayerInfo]

class PlayerGameInfo(PlayerBase):
    """Información extendida de un jugador en partida iniciada"""
    is_host: bool = False
    hand_count: int = 0  # Cantidad de cartas en mano
    hand_cards: List[CardBase] = []
    hand_secrets: List[SecretBase] = []
    
    # Podemos agregar propiedades computadas si quieres mantener la consistencia de nombres
    @property
    def is_murderer(self) -> bool:
        return self.murderer
    
    @property
    def is_accomplice(self) -> bool:
        return self.accomplice

class DraftCard(BaseModel):
    card_id: int
    description: str
    card_type: str

class CardSelectionRequest(BaseModel):
    player_id: int
    game_id: int
    selected_card_id: int
    event_name: str = "card_selection"
    event_card_id: Optional[int] = None
    available_cards: Optional[List[CardBase]] = None
    to_player_id: Optional[int] = None

class CardSelectionResponse(BaseModel):
    message: str
    game_id: int
    player_id: int
    selected_card: CardBase
    remaining_hand: List[CardBase]
    discarded_cards: List[CardBase]

# Schema para representar un Set completo
class DetectiveSetResponse(BaseModel):
    model_config = {"from_attributes": True}
    
    set_id: int
    game_id: int
    player_id: int
    player_name: str  # Para frontend
    detective_type: str
    status: str  # "incomplete", "complete", "played"
    cards_required: int
    current_cards: int
    cards: List[CardBase]  # Las cartas que tiene el set

class GameStartedResponse(BaseModel):
    """Respuesta para partida iniciada"""
    game_id: int
    state: str
    current_turn_player_id: int
    turn_order: List[int]
    host_id: Optional[int] = None
    murderer_player_id: Optional[int] = None
    accomplice_player_id: Optional[int] = None
    total_players: int
    players: List[PlayerGameInfo]
    remaining_cards: int = 0
    draft_cards: List[DraftCard] = None
    detective_sets: List[DetectiveSetResponse] = []

# Para jugar cartas individuales O crear sets
class PlayCardRequest(BaseModel):
    player_id: int
    game_id: int
    card_ids: Optional[List[int]] = None  # Para crear set
    #target_set_id: Optional[int] = None

# Para completar acciones
class ChoosePlayerRequest(BaseModel):
    player_id: int
    game_id: int
    set_id: int              # ID del set a usar
    target_player_id: int    # Jugador elegido
    

class ChooseSecretRequest(BaseModel):
    player_id: int
    game_id: int  
    set_id: int              # ID del set a usar
    secret_id: int          # Secreto elegido

class PlayCardResponse(BaseModel):
    message: str
    event_executed: str
    game_id: int
    player_id: int
    additional_data: Optional[dict] = None

class ChoosePlayerEventRequest(BaseModel):
    """Request genérico para eventos que requieren elegir un jugador objetivo."""
    player_id: int          # jugador que jugó el evento
    game_id: int
    target_player_id: int   # jugador objetivo
    secret_id: Optional[int] = None  # en caso de que el evento requiera un secreto
    event_card_id: Optional[int] = None
    

class ChooseSetEventRequest(BaseModel):
    player_id: int
    game_id: int
    set_id: int  # ID del set a robar
    event_type: Literal["another_victim", "add_card_to_set"]
    card_id: Optional[int] = None
    #card_id: int
    
class ElegirSecretoEventRequest(BaseModel):
    """Request para eventos que requieren elegir un secreto"""
    player_id: int
    game_id: int
    secret_id: int
    event_card_id: Optional[int] = None

class RobarDraftRequest(BaseModel):
    game_id: int
    player_id: int
    card_id: int

class NotSoFastPlayRequest(BaseModel):
    """
    Request para jugar 'Not So Fast' y cancelar un efecto.
    - effect_type:
        - 'event': requiere event_code y actor_player_id (event_card_id opcional)
        - 'detective_set': requiere set_id (detective_type opcional)
    """
    game_id: int
    player_id: int                   # quien juega Not So Fast
    effect_type: Literal["event", "detective_set"]

    # Campos para effect_type == "event"
    actor_player_id: Optional[int] = None
    event_card_id: Optional[int] = None

    # Campos para effect_type == "detective_set"
    set_id: Optional[int] = None

    @model_validator(mode="after")
    def _validate_conditional_fields(self):
        if self.effect_type == "event":
            if self.actor_player_id is None:
                raise ValueError("Para effect_type='event' se requiere actor_player_id")
        elif self.effect_type == "detective_set":
            if self.set_id is None:
                raise ValueError("Para effect_type='detective_set' se requiere set_id")
        return self

class ConfirmEventEffectRequest(BaseModel):
    """
    Confirmación de que no se jugará Not So Fast y se debe aplicar el efecto original.
    Solo para eventos.
    """
    game_id: int
    player_id: int            # actor que jugó la carta de evento
    event_card_id: int        # id de la carta de evento en mano del actor
    
class ElegirDireccionEventRequest(BaseModel):
    game_id: int
    player_id: int
    event_card_id: Optional[int] = None
    direction: Literal["left", "right"]


class EnviarCartaRequest(BaseModel):
    game_id: int
    from_player_id: int
    to_player_id: int
    card_id: int
    event_card_id: Optional[int] = None
