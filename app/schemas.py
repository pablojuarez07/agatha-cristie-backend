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
    card_type: str
    description: str

class SecretBase(BaseModel):
    secret_id: int
    secret_type: str
    description: str

class PlayerBase(BaseModel):
    player_id: int
    name: str
    birthday: Optional[date] = None
    #cards: List[CardBase] = []
    avatar: str
    #murderer: bool = False

class GameBase(BaseModel):
    game_id: int
    state: GameStateBase
    max_players: int
    min_players: int
    #players: List[PlayerBase] = []
    host_id: int
    #deck_regular: List[CardBase] = []
    #deck_discard: List[CardBase] = []

# Schemas para requests/responses
