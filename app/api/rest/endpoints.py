from fastapi import APIRouter, status, Depends, Body
from typing import List, Annotated
from app import models
from app.database import SessionLocal, engine, get_db
from sqlalchemy.orm import Session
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
    
@router.post("/crear_partida/{ws_id}", status_code=status.HTTP_201_CREATED)
async def crear_partida(request: CrearPartidaRequest, ws_id: str, db: Session = Depends(get_db)):
    """Crea una nueva partida"""
    game = request.game
    player = request.player
    return await create_game_logic(game, player, ws_id, db)

@router.post("/unirse_partida/{game_id}/{ws_id}", response_model=dict, status_code=status.HTTP_201_CREATED)
async def unirse_partida(game_id: int, request: PlayerBase, ws_id: str, db: Session = Depends(get_db)):
    """Unirse a una partida existente"""
    return await join_game_logic(game_id, request, ws_id, db)

@router.put("/iniciar_partida/{game_id}", response_model=dict, status_code=status.HTTP_200_OK)
async def iniciar_partida(game_id: int, db: Session = Depends(get_db)):
    """Iniciar una partida"""
    return await init_game_logic(game_id, db)

@router.put("/descartar", response_model=dict)
async def descartar_cartas(discard_request: DiscardRequest, db: db_dependency):
    """Descartar cartas de la mano de un jugador"""
    try:
        return await discard_cards_logic(discard_request.model_dump(), db)
    except HTTPException:
        raise  # Re-lanza las HTTPExceptions que ya manejamos
    except Exception as e:
        # Captura cualquier otra excepción y la convierte en 500
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}")

@router.put("/pasar_turno/{game_id}", response_model=dict, status_code=status.HTTP_200_OK)
async def pasar_turno(game_id: int, db: Session = Depends(get_db)):
    """Pasar turno"""
    return await next_turn_logic(game_id, db)

@router.put("/robar/{game_id}/{player_id}", response_model=dict, status_code=status.HTTP_201_CREATED)
async def robar(game_id: str, player_id: str, db=Depends(get_db)) -> dict:
    """Robar cartas"""
    return await robar_logic(game_id, player_id, db)

@router.put("/jugar_carta", response_model=PlayCardResponse, status_code=status.HTTP_200_OK)
async def jugar_carta(play_request: PlayCardRequest, db: db_dependency):
    """
    Jugar una carta de la mano del jugador.
    El gestor de eventos determinará qué acción ejecutar según la descripción de la carta.
    """
    try:
        return await play_card_logic(play_request.model_dump(), db)
    except HTTPException:
        raise  # Re-lanza las HTTPExceptions que ya manejamos
    except Exception as e:
        # Captura cualquier otra excepción y la convierte en 500
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}"
        )

@router.put("/elegir_jugador_set", response_model=dict, status_code=status.HTTP_200_OK)
async def detectives_choose_player(body: ChoosePlayerRequest, db: db_dependency):
    """
    Completa la acción de un set de detectives que requiere elegir jugador.
    """
    return await choose_player_logic(body.model_dump(), db)

@router.put("/elegir_secreto_set", response_model=dict, status_code=status.HTTP_200_OK)
async def detectives_choose_secret(body: ChooseSecretRequest, db: db_dependency):
    """
    Completa la acción de un set de detectives que requiere elegir secreto.
    """
    return await choose_secret_logic(body.model_dump(), db)

@router.put("/elegir_carta", response_model=CardSelectionResponse, status_code=status.HTTP_200_OK)
async def elegir_carta(body: CardSelectionRequest, db: db_dependency):
    """
    Endpoint genérico para seleccionar una carta del mazo de descarte
    """
    try:
        return await process_card_selection_logic(body.model_dump(), db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al seleccionar carta: {str(e)}"
        )
    
@router.put("/elegir_jugador_evento", response_model=dict, status_code=status.HTTP_200_OK)
async def event_choose_player(body: ChoosePlayerEventRequest, db: db_dependency):
    """
    Completa la acción de un evento que requiere elegir jugador (genérico).
    """
    try:
        return await choose_player_event_logic(body.model_dump(), db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}"
        )
    
@router.put("/elegir_secreto_evento", response_model=dict, status_code=status.HTTP_200_OK)
async def event_elegir_secreto(body: ElegirSecretoEventRequest, db: db_dependency):
    """
    Completa la acción de un evento que requiere robar un secreto (genérico).
    """
    try:
        return await robar_secreto_event_logic(body.model_dump(), db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}"
        )


@router.put("/elegir_set_evento", response_model=dict, status_code=status.HTTP_200_OK)
async def event_choose_set(body: ChooseSetEventRequest, db: db_dependency):
    """
    Completa la acción de Another Victim eligiendo un set objetivo.
    """
    try:
        return await choose_set_event_logic(body.model_dump(), db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno del servidor: {str(e)}"
        )
        
@router.put("/robar_draft", status_code=status.HTTP_200_OK)
async def robar_draft(
    request: RobarDraftRequest,
    db: Annotated[Session, Depends(get_db)]
):
    """
    Roba una carta del mazo draft y la asigna al jugador.
    Reemplaza la carta robada con la siguiente del mazo regular.
    Retorna las cartas draft actualizadas y la mano del jugador.
    """
    try:
        result = await robar_draft_logic(request.dict(), db)
        return result
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error interno: {str(e)}")
    
@router.put("/elegir_direccion_evento")
async def elegir_direccion_evento(payload: ElegirDireccionEventRequest, db=Depends(get_db)):
    """
    Elegir dirección para Dead Card Folly.
    payload: { game_id, player_id, event_card_id, direction: "left"|"right" }
    """
    return await choose_direction_event_logic(payload.model_dump(), db)

@router.put("/enviar_carta")
async def enviar_carta(payload: EnviarCartaRequest, db=Depends(get_db)):
    """
    Enviar carta entre jugadores (eventos o devious).
    payload: { game_id, from_player_id, to_player_id, card_id }
    """
    return await enviar_carta_logic(payload.model_dump(), db)

@router.delete("/abandonar_partida/{player_id}/{ws_id}", status_code=status.HTTP_200_OK)
async def abandonar_partida(
    player_id: int,
    ws_id: str,
    db: Annotated[Session, Depends(get_db)]
):
    """
    Elimina al jugador del lobby si no es host y la partida no inició.
    Si es host, elimina la partida completa (solo si no inició).
    """
    try:
        return await abandon_game_logic(player_id, ws_id, db)
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error en abandonar_partida: {str(e)}")

@router.put("/jugar_not_so_fast", response_model=dict, status_code=status.HTTP_200_OK)
async def jugar_not_so_fast(body: NotSoFastPlayRequest, db: db_dependency):
    return await play_not_so_fast_logic(body.model_dump(), db)

@router.put("/confirmar_evento", response_model=dict, status_code=status.HTTP_200_OK)
async def confirmar_evento(body: ConfirmEventEffectRequest, db: db_dependency):
    return await confirmar_evento_logic(body.model_dump(), db)