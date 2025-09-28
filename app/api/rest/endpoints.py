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
                player_id=1, 
                game_id=1, 
                card_type="arma", 
                description="Candelabro",
                discarded=False
            ),
            models.Card(
                player_id=1, 
                game_id=1, 
                card_type="lugar", 
                description="Sala de billar",
                discarded=False
            ),
            models.Card(
                player_id=1, 
                game_id=1, 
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
    
@router.post("/test_repartir_cartas/{game_id}", status_code=status.HTTP_200_OK)
async def test_repartir_cartas(game_id: int, db: db_dependency):
    """Endpoint temporal para probar el reparto inicial de cartas (crea cartas automáticamente)"""
    try:
        # Verificar que la partida existe
        game = db.query(models.Game).filter(models.Game.game_id == game_id).first()
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        
        # Verificar que hay jugadores en la partida
        players = db.query(models.Player).filter(models.Player.game_id == game_id).all()
        if not players:
            raise HTTPException(status_code=404, detail="No hay jugadores en la partida")
        
        # LIMPIAR CARTAS EXISTENTES (para empezar desde 0)
        db.query(models.Card).filter(models.Card.game_id == game_id).delete()
        
        # CREAR CARTAS DE PRUEBA EN EL MAZO
        # Definir tipos de cartas para el juego
        tipos_cartas = [
            # Armas
            {"tipo": "arma", "descripciones": ["Candelabro", "Cuerda", "Pistola", "Cuchillo", "Tubería", "Veneno"]},
            # Lugares
            {"tipo": "lugar", "descripciones": ["Sala de Billar", "Biblioteca", "Conservatorio", "Comedor", "Cocina", "Jardín"]},
            # Sospechosos
            {"tipo": "sospechoso", "descripciones": ["Sr. Verde", "Srta. Escarlata", "Prof. Morado", "Sra. Blanco", "Coronel Mostaza", "Sra. Azul"]}
        ]
        
        # Crear suficientes cartas para todos los jugadores + extras
        cartas_por_tipo = 10  # Suficiente para 3 jugadores (6 cartas cada uno = 18) + sobrantes
        cartas_creadas = 0
        
        for tipo_info in tipos_cartas:
            for i in range(cartas_por_tipo):
                carta = models.Card(
                    game_id=game_id,
                    player_id=None,  # En el mazo (sin dueño)
                    card_type=tipo_info["tipo"],
                    description=f"{tipo_info['descripciones'][i % len(tipo_info['descripciones'])]} #{i+1}",
                    discarded=False
                )
                db.add(carta)
                cartas_creadas += 1
        
        db.flush()  # Guardar las cartas sin hacer commit aún
        
        print(f"✅ Se crearon {cartas_creadas} cartas en el mazo para la partida {game_id}")
        
        # VERIFICAR QUE LOS JUGADORES TIENEN 0 CARTAS (limpiar cualquier carta existente)
        for player in players:
            # Asegurar que no tengan cartas asignadas
            db.query(models.Card).filter(
                models.Card.game_id == game_id,
                models.Card.player_id == player.player_id
            ).update({"player_id": None})
        
        # ESTADO ANTES del reparto
        estado_antes = {}
        for player in players:
            cartas_antes = db.query(models.Card).filter(
                models.Card.game_id == game_id,
                models.Card.player_id == player.player_id,
                models.Card.discarded.is_(False)
            ).all()
            
            estado_antes[player.player_id] = {
                "player_name": player.name,
                "cartas_antes": len(cartas_antes),
                "detalle_cartas_antes": []
            }
        
        # Contar cartas en mazo antes del reparto
        cartas_mazo_antes = db.query(models.Card).filter(
            models.Card.game_id == game_id,
            models.Card.player_id.is_(None),
            models.Card.discarded.is_(False)
        ).count()
        
        print(f"📊 Estado antes - Cartas en mazo: {cartas_mazo_antes}, Jugadores: {len(players)}")
        
        # EJECUTAR EL REPARTO
        deal_cards_logic(game_id, db)
        
        # ESTADO DESPUÉS del reparto
        estado_despues = {}
        for player in players:
            cartas_despues = db.query(models.Card).filter(
                models.Card.game_id == game_id,
                models.Card.player_id == player.player_id,
                models.Card.discarded.is_(False)
            ).all()
            
            estado_despues[player.player_id] = {
                "player_name": player.name,
                "cartas_despues": len(cartas_despues),
                "detalle_cartas": [
                    {
                        "card_id": c.card_id, 
                        "card_type": c.card_type, 
                        "description": c.description
                    } for c in cartas_despues
                ]
            }
        
        # Verificar cartas restantes en el mazo después
        cartas_mazo_despues = db.query(models.Card).filter(
            models.Card.game_id == game_id,
            models.Card.player_id.is_(None),
            models.Card.discarded.is_(False)
        ).count()
        
        # VERIFICACIONES FINALES
        todos_tienen_6_cartas = all(
            estado_despues[player.player_id]["cartas_despues"] == HAND_SIZE 
            for player in players
        )
        
        cartas_repartidas_correctamente = (
            cartas_mazo_antes - cartas_mazo_despues == len(players) * HAND_SIZE
        )
        
        # Información detallada de las cartas repartidas
        cartas_repartidas = []
        for player in players:
            for carta in estado_despues[player.player_id]["detalle_cartas"]:
                cartas_repartidas.append({
                    "player_id": player.player_id,
                    "player_name": player.name,
                    **carta
                })
        
        return {
            "message": "Reparto inicial de cartas ejecutado exitosamente",
            "game_id": game_id,
            "configuracion_prueba": {
                "cartas_creadas_en_mazo": cartas_creadas,
                "total_jugadores": len(players),
                "cartas_por_jugador": HAND_SIZE,
                "cartas_esperadas_repartidas": len(players) * HAND_SIZE
            },
            "resumen": {
                "cartas_en_mazo_antes": cartas_mazo_antes,
                "cartas_en_mazo_despues": cartas_mazo_despues,
                "cartas_repartidas": cartas_mazo_antes - cartas_mazo_despues,
                "cartas_sobrantes_en_mazo": cartas_mazo_despues
            },
            "estado_antes": estado_antes,
            "estado_despues": estado_despues,
            "detalle_cartas_repartidas": cartas_repartidas,
            "verificacion": {
                "todos_tienen_6_cartas": todos_tienen_6_cartas,
                "cartas_repartidas_correctamente": cartas_repartidas_correctamente,
                "test_exitoso": todos_tienen_6_cartas and cartas_repartidas_correctamente
            }
        }
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en prueba: {str(e)}")
