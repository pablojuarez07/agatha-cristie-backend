from enum import Enum
from datetime import date
from typing import List, Optional
from pydantic import BaseModel

class GameStateBase(str, Enum):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"

class CardBase(BaseModel):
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
    secret_type: str
    description: str

class PlayerBase(BaseModel):
    player_id: int
    partida_id: int
    name: str
    birthday: Optional[date] = None
    avatar: str
    murderer: bool = False

class GameBase(BaseModel):
    game_id: int
    state: GameStateBase
    max_players: int
    min_players: int
    host_id: int

class StolenDTO(BaseModel):
    game_id: int
    player_id: int
    stolen_cards: List[CardBase]
    remaining: int
# Schemas para requests/responses
