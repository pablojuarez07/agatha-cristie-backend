from enum import Enum
from datetime import date
from typing import List, Optional
from pydantic import BaseModel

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

class GameStartedResponse(BaseModel):
    """Respuesta para partida iniciada"""
    game_id: int
    state: str
    current_turn_player_id: int
    host_id: Optional[int] = None
    murderer_player_id: Optional[int] = None
    accomplice_player_id: Optional[int] = None
    total_players: int
    players: List[PlayerGameInfo]
    remaining_cards: int = 0
    draft_cards: List[DraftCard] = None

class PlayCardRequest(BaseModel):
    player_id: int
    game_id: int
    card_id: int

class PlayCardResponse(BaseModel):
    message: str
    event_executed: str
    game_id: int
    player_id: int
    additional_data: Optional[dict] = None

class DetectiveSetBase(BaseModel):
    model_config = {"from_attributes": True}
    
    set_id: int
    game_id: int
    player_id: int
    detective_type: str
    status: str
    cards_required: int
    current_cards: int = 0

class PlaySetRequest(BaseModel):
    player_id: int
    game_id: int
    detective_type: str
    target_player_id: Optional[int] = None  # Para elegir jugador objetivo
    secret_id: Optional[int] = None  # Para elegir secreto objetivo

class ChoosePlayerRequest(BaseModel):
    player_id: int
    game_id: int
    detective_type: str
    target_player_id: int

class ChooseSecretRequest(BaseModel):
    player_id: int
    game_id: int
    detective_type: str
    secret_id: int

class PlaySetResponse(BaseModel):
    success: bool
    message: str
    detective_type: str
    action_taken: str  # "player_chosen", "secret_chosen", "completed"
    target_player_id: Optional[int] = None
    secret_id: Optional[int] = None
