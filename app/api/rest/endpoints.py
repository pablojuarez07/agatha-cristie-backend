from fastapi import APIRouter, HTTPException, status, Depends
from typing import List, Annotated
from app import models
from app.database import SessionLocal, engine
from sqlalchemy.orm import Session
from app.api.websocket.endpoints import manager # es para el websocket 
#from core.models import GameCreate, JoinGameRequest, DiscardRequest, RobarRequest
from app.crud import (
    get_all_games_logic,
    get_lobby_logic,
    get_game_started_logic,
    create_game_logic,
    join_game_logic
)
from app.schemas import *

router = APIRouter()

models.Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

db_dependency = Annotated[Session, Depends(get_db)]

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

@router.post("/crear_partida", status_code=status.HTTP_201_CREATED)
async def crear_partida(newgame: GameBase, db: db_dependency):
    db_game = models.Game(**newgame.model_dump())
    db.add(db_game)
    db.commit()
    """Crea una nueva partida"""

"ESTE ENDPOINT SOLO ESTA PARA PROBAR LA BASE DE DATOS, LUEGO SE QUITA"""
@router.post("/crear_jugador", status_code=status.HTTP_201_CREATED)
async def crear_jugador(newplayer: PlayerBase, db: db_dependency):
    db_player = models.Player(**newplayer.model_dump())
    db.add(db_player)
    db.commit()
    """Crea una nueva partida"""

@router.post("/unirse_partida/{player_id}/{game_id}", response_model=dict)
async def unirse_partida(join_data):
    """Unirse a una partida existente"""
    return True

@router.put("/iniciar_partida/{game_id}", response_model=dict)
async def iniciar_partida(game_id: int, player_id: int):
    """Iniciar una partida"""
    # Esta función se implementaría de manera similar
    return True

@router.put("/descartar/{card_id}/{player_id}", response_model=dict)
async def descartar(discard_data):
    """Descartar cartas"""
    # Esta función se implementaría de manera similar
    return True

@router.put("/pasar_turno", response_model=dict)
async def pasar_turno(game_id: int, player_id: int):
    """Pasar turno"""
    # Esta función se implementaría de manera similar
    return True

@router.put("/robar/{player_id}", response_model=dict)
async def robar(player_id: int, robar_data):
    """Robar cartas"""
    # Esta función se implementaría de manera similar
    return True