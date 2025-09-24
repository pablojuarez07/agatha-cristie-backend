from fastapi import APIRouter, HTTPException, status, Depends
from typing import List, Annotated
from app import models
from app.database import SessionLocal, engine
from sqlalchemy.orm import Session
from app.schemas import PlayerHandResponse
from app.crud import get_player_hand_logic
from app.api.websocket.endpoints import manager # es para el websocket 
#from core.models import GameCreate, JoinGameRequest, DiscardRequest, RobarRequest
from app.schemas import *
from app.game.services import *
from app.crud import (
    get_all_games_logic,
    get_lobby_logic,
    get_game_started_logic,
    create_game_logic,
    join_game_logic
)

router = APIRouter()

models.Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

db_dependency = Annotated[Session, Depends(get_db)]

@router.get("/partidas", response_model=List[GameBase])
async def get_partidas():
    """Devuelve los datos de todas las partidas"""
    return []

@router.get("/partida/{game_id}/lobby", response_model=dict)
async def get_lobby(game_id: int):
    """Devuelve la información del lobby"""
    return {"ok": True}

@router.get("/partida/{game_id}/iniciada", response_model=dict)
async def get_partida_iniciada(game_id: int):
    """Devuelve la información de la partida iniciada"""
    return {"ok": True}

@router.post("/crear_partida/{ws_id}", status_code=status.HTTP_201_CREATED)
async def crear_partida(request: CrearPartidaRequest, ws_id: str, db=db_dependency):
    """Crea una nueva partida"""
    game = request.game
    player = request.player
    game.state
    return create_game_logic(game, player, ws_id, db)

@router.post("/unirse_partida/{game_id}/{ws_id}", response_model=dict)
async def unirse_partida(join_data):
    """Unirse a una partida existente"""
    return True

@router.put("/iniciar_partida/{game_id}", response_model=dict)
async def iniciar_partida(game_id: int, player_id: int):
    """Iniciar una partida"""

    return {"ok": True}

@router.put("/descartar/", response_model=dict)
async def descartar(discard_data):
    """Descartar cartas"""
    
    return {"ok": True}

@router.put("/pasar_turno", response_model=dict)
async def pasar_turno(game_id: int, player_id: int):
    """Pasar turno"""
    
    return {"ok": True}

@router.put("/robar/{game_id}/{player_id}", response_model=StolenDTO)
async def robar(game_id: int,
                player_id: int,
                db=Depends(get_db)) -> StolenDTO:
    """Robar cartas"""

    game_service = GameService(db)
    player_service = PlayerService(db)

    # WARNING: este valor tiene que ser un  valor constante definido
    # lo dejo que sea negativo por algun error para identificar
    
    amount = 6 - player_service.player_hand_count(game_id, player_id)
     
    stolen_cards = game_service.give_normal_card(game_id, player_id, amount)
    remaining = game_service.remaining_cards(game_id)

    stolen_cards_dto = [CardBase.from_orm(c) for c in stolen_cards]

    # falta implementar paso del DTO por websocket
    return StolenDTO( 
        game_id=game_id,
        player_id=player_id,
        stolen_cards=stolen_cards,
        remaining=remaining
    )
    
@router.get("/jugador/mano/{player_id}/{game_id}", response_model=PlayerHandResponse)
async def obtener_mano_jugador(player_id: int, game_id: int, db: db_dependency):
    """Obtener las cartas en la mano de un jugador"""
    return get_player_hand_logic(player_id, game_id, db)

"ESTE ENDPOINT SOLO ESTA PARA PROBAR LA BASE DE DATOS, LUEGO SE QUITA"""
@router.post("/crear_jugador/", status_code=status.HTTP_201_CREATED)
async def crear_jugador(newplayer: PlayerBase, db: db_dependency):
    """Crea una nueva partida"""