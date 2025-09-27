from fastapi import APIRouter, status, Depends
from typing import List, Annotated
from app import models
from app.database import SessionLocal, engine, get_db
from sqlalchemy.orm import Session
from app.schemas import PlayerHandResponse
from app.api.websocket.endpoints import manager # es para el websocket 
from app.crud import *
from app.schemas import *
from app.game.services import *

router = APIRouter()

models.Base.metadata.create_all(bind=engine)


db_dependency = Annotated[Session, Depends(get_db)]

@router.get("/partidas", response_model=List[GameBase], status_code=status.HTTP_200_OK)
async def get_partidas():
    """Devuelve los datos de todas las partidas"""
    return []

@router.get("jugador/{player_id}/partida/{game_id}/mano", response_model=PlayerHandResponse, status_code=status.HTTP_200_OK)
async def obtener_mano_jugador(player_id: int, game_id: int, db: db_dependency):
    """Obtener las cartas en la mano de un jugador"""
    return {"ok": True}

@router.get("/partida/{game_id}/lobby", response_model=LobbyResponse, status_code=status.HTTP_200_OK)
async def get_lobby(game_id: int, db: db_dependency):
    """Devuelve la información del lobby de una partida"""
    try:
        return get_lobby_logic(game_id, db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}")
    
@router.get("/partida/{game_id}/iniciada", response_model=dict, status_code=status.HTTP_200_OK)
async def get_partida_iniciada(game_id: int):
    """Devuelve la información de la partida iniciada"""
    return {"ok": True}

@router.post("/crear_partida/{ws_id}", response_model=dict ,status_code=status.HTTP_201_CREATED)
async def crear_partida(request: CrearPartidaRequest, ws_id: str, db: Session = Depends(get_db)):
    """Crea una nueva partida"""
    return {"ok": True}

@router.post("/unirse_partida/{game_id}/{ws_id}", response_model=dict, status_code=status.HTTP_201_CREATED)
async def unirse_partida(game_id: int, request: PlayerBase, ws_id: str, db: Session = Depends(get_db)):
    """Unirse a una partida existente"""
    return await join_game_logic(game_id, request, ws_id, db)

"ESTE ENDPOINT SOLO ESTA PARA PROBAR LA BASE DE DATOS, LUEGO SE QUITA"
@router.post("/test_database_connection", status_code=status.HTTP_201_CREATED)
async def crear_jugador(newplayer: PlayerBase, db: db_dependency):
    db_player = models.Player(**newplayer.model_dump())
    db.add(db_player)
    db.commit()

@router.put("/iniciar_partida/{game_id}", response_model=dict, status_code=status.HTTP_200_OK)
async def iniciar_partida(game_id: int, player_id: int):
    """Iniciar una partida"""
    return {"ok": True}

@router.put("/descartar/", response_model=dict, status_code=status.HTTP_200_OK)
async def descartar(discard_request: DiscardRequest, db: db_dependency):
    """Descartar cartas"""
    return {"ok": True}

@router.put("/pasar_turno", response_model=dict, status_code=status.HTTP_200_OK)
async def pasar_turno(game_id: int, player_id: int):
    """Pasar turno"""
    return {"ok": True}

@router.put("/robar/{game_id}/{player_id}", response_model=dict, status_code=status.HTTP_201_CREATED)
async def robar(game_id: str, player_id: str, db=Depends(get_db)) -> dict:
    """Robar cartas"""

    # vemos si hay conexiones en esa aprtida
    has_connections = any(g == game_id for g, w, ws in manager.connections)
    if not has_connections:
        raise HTTPException(status_code=404, detail=f"No hay conexiones activas para la partida {game_id}")
    
    game_service = GameService(db)
    player_service = PlayerService(db)

    game_id_int = int(game_id)
    player_id_int = int(player_id)
    
    # WARNING: este valor tiene que ser un  valor constante definido
    # lo dejo que sea negativo por algun error para identificar

    all_cards = db.query(Card).filter(Card.game_id == game_id_int).all()
    
    amount = 6 - player_service.player_hand_count(game_id_int, player_id_int)
     
    stolen_cards = game_service.give_normal_card(game_id_int, player_id_int, amount)
    remaining = game_service.remaining_cards(game_id_int)

    stolen_cards_list = [CardBase.from_orm(c) for c in stolen_cards]

    payload = StolenDTO(message = "Robar Cartas",
                        game_id = game_id,
                        player_id = player_id,
                        stolen_cards = stolen_cards_list,
                        remaining = remaining
                        )
        
    payload_json = payload.json()
    
    await manager.broadcast(payload_json, game_id)
     
    return payload.model_dump()
    
