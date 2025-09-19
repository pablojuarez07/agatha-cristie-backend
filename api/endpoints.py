from fastapi import APIRouter, HTTPException, status
from typing import List
from core.models import GameCreate, JoinGameRequest, DiscardRequest, RobarRequest
from core.game_logic import (
    get_all_games_logic,
    get_lobby_logic,
    get_game_started_logic,
    create_game_logic,
    join_game_logic
)

router = APIRouter()

@router.get("/partidas", response_model=List[dict])
async def get_partidas():
    """Devuelve los datos de todas las partidas"""
    return get_all_games_logic()

@router.get("/partida/{game_id}/lobby", response_model=dict)
async def get_lobby(game_id: int):
    """Devuelve la información del lobby"""
    return get_lobby_logic(game_id)

@router.get("/partida/{game_id}/iniciada", response_model=dict)
async def get_partida_iniciada(game_id: int):
    """Devuelve la información de la partida iniciada"""
    return get_game_started_logic(game_id)

@router.post("/crear_partida", response_model=dict)
async def crear_partida(game_data: GameCreate):
    """Crea una nueva partida"""
    return create_game_logic(game_data)

@router.post("/unirse_partida", response_model=dict)
async def unirse_partida(join_data: JoinGameRequest):
    """Unirse a una partida existente"""
    return join_game_logic(join_data)

@router.put("/iniciar_partida/{game_id}", response_model=dict)
async def iniciar_partida(game_id: int, player_id: int):
    """Iniciar una partida"""
    # Esta función se implementaría de manera similar
    return {"game_id": game_id, "player_id": player_id}

@router.put("/descartar", response_model=dict)
async def descartar(discard_data: DiscardRequest):
    """Descartar cartas"""
    # Esta función se implementaría de manera similar
    return {
        "game_id": discard_data.game_id,
        "player_id": discard_data.player_id,
        "cards": [discard_data.carta_id]
    }

@router.put("/pasar_turno", response_model=dict)
async def pasar_turno(game_id: int, player_id: int):
    """Pasar turno"""
    # Esta función se implementaría de manera similar
    return {"game_id": game_id, "player_id": player_id}

@router.put("/robar/{player_id}", response_model=dict)
async def robar(player_id: int, robar_data: RobarRequest):
    """Robar cartas"""
    # Esta función se implementaría de manera similar
    return {
        "game_id": robar_data.game_id,
        "player_id": player_id,
        "cards": robar_data.cards
    }