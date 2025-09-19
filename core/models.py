from enum import Enum
from datetime import date
from typing import List, Optional
from pydantic import BaseModel

class GameState(str, Enum):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"

class Player(BaseModel):
    player_id: int
    player_name: str
    birthday: Optional[date] = None
    avatar: str

class Card(BaseModel):
    card_id: int
    card_type: str
    value: str

class Game(BaseModel):
    game_id: int
    state: GameState
    max_players: int
    min_players: int
    players: List[Player] = []
    host: Player
    deck_r: List[Card] = []
    deck_d: List[Card] = []

# Schemas para requests/responses
class GameCreate(BaseModel):
    max_players: int
    min_players: int
    player: Player

class JoinGameRequest(BaseModel):
    player: Player
    game_id: int

class DiscardRequest(BaseModel):
    carta_id: int
    player_id: int
    game_id: int

class RobarRequest(BaseModel):
    player_id: int
    game_id: int
    cards: List[int]