from typing import Dict
from core.models import Game, Player

# Almacenamiento en memoria (simula una base de datos)
games_db: Dict[int, Game] = {}
players_db: Dict[int, Player] = {}

def get_game(game_id: int) -> Game:
    return games_db.get(game_id)

def save_game(game: Game) -> None:
    games_db[game.game_id] = game

def get_player(player_id: int) -> Player:
    return players_db.get(player_id)

def save_player(player: Player) -> None:
    players_db[player.player_id] = player

def get_all_games() -> Dict[int, Game]:
    return games_db

def generate_game_id() -> int:
    return max(games_db.keys()) + 1 if games_db else 1