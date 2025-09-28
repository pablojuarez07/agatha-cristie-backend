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
async def get_partidas(db: Session = Depends(get_db)):
    """Devuelve los datos de todas las partidas"""
    return get_all_games_logic(db)

# @router.get("jugador/{player_id}/partida/{game_id}/mano", response_model=PlayerHandResponse, status_code=status.HTTP_200_OK)
# async def obtener_mano_jugador(player_id: int, game_id: int, db: db_dependency):
#    """Obtener las cartas en la mano de un jugador"""
#    return {"ok": True}

@router.get("/partida/{game_id}/iniciada", response_model=GameStartedResponse, status_code=status.HTTP_200_OK)
async def get_partida_iniciada(game_id: int, db: db_dependency):
    """Devuelve la información detallada de una partida iniciada"""
    try:
        return get_game_started_logic(game_id, db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}"
        )

@router.get("/partida/{game_id}/lobby", response_model=dict, status_code=status.HTTP_200_OK)
async def get_lobby(game_id: int):
    """Devuelve la información del lobby"""
    return {"ok": True}

@router.get("/partida/{game_id}/iniciada", response_model=dict, status_code=status.HTTP_200_OK)
async def get_partida_iniciada(game_id: int):
    """Devuelve la información de la partida iniciada"""
    return {"ok": True}

@router.post("/crear_partida/{ws_id}", status_code=status.HTTP_201_CREATED)
async def crear_partida(request: CrearPartidaRequest, ws_id: str, db: Session = Depends(get_db)):
    """Crea una nueva partida"""
    game = request.game
    player = request.player
    return await create_game_logic(game, player, ws_id, db)

@router.post("/unirse_partida/{player_id}/{game_id}", response_model=dict)
async def unirse_partida(join_data):
    """Unirse a una partida existente"""
    return {"ok": True}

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

@router.put("/descartar", response_model=dict)
async def descartar_cartas(discard_request: DiscardRequest, db: db_dependency):
    """Descartar cartas de la mano de un jugador"""
    return discard_cards_logic(discard_request.model_dump(), db)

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


@router.post("/crear_carta_prueba", status_code=status.HTTP_201_CREATED)
async def crear_carta_prueba(db: db_dependency):
    """Crear cartas de prueba para testing"""
    try:
        # Crear algunas cartas de prueba para el jugador 1, partida 1
        cartas_prueba = [
            models.Card(
                player_id=6, 
                game_id=2, 
                card_type="arma", 
                description="Candelabro",
                discarded=False
            ),
            models.Card(
                player_id=6, 
                game_id=2, 
                card_type="lugar", 
                description="Sala de billar",
                discarded=False
            ),
            models.Card(
                player_id=6, 
                game_id=2, 
                card_type="sospechoso", 
                description="Srta. Escarlata",
                discarded=False
            )
        ]
        
        for carta in cartas_prueba:
            db.add(carta)
        
        db.commit()
        return {"message": "Cartas de prueba creadas correctamente"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

"ESTE ENDPOINT SOLO ESTA PARA PROBAR LA BASE DE DATOS, LUEGO SE QUITA"""
@router.post("/crear_jugador", status_code=status.HTTP_201_CREATED)
async def crear_jugador(newplayer: PlayerBase, db: db_dependency):
    db_player = models.Player(**newplayer.model_dump())
    db.add(db_player)
    db.commit()
