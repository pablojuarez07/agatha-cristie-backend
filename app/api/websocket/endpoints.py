from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app import schemas

router = APIRouter()

@router.websocket("/ws/partida_empieza")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "state": f"{game.state}"
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")


@router.websocket("/ws/partida_creada")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "state": f"{game.state}",
                "min_players": f"{game.min_players}",
                "max_players": f"{game.max_players}",
                # "players_count": f"{game.players_count}"
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")
        
        
@router.websocket("/ws/jugador_entro")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
                player = schemas.PlayerBase(**data)
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "state": f"{game.state}",
                # "players": f"{game.players_count}"
                "player_id": f"{player.player_id}",
                "player_name": f"{player.name}",
                "player_birthday": f"{player.birthday}",
                "player_avatar": f"{player.avatar}"
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")
        
        
@router.websocket("/ws/jugador_descarta")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
                player = schemas.PlayerBase(**data)
                # cards = [schemas.CardBase(**data)] ???
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "player_id": f"{player.player_id}",
                "player": f"{player}",
                # "deck_d": f"{cards}" ???
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")
        
        
@router.websocket("/ws/jugador_repone")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
                player = schemas.PlayerBase(**data)
                # cards = [schemas.CardBase(**data)] ???
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "player_id": f"{player.player_id}",
                "player": f"{player}",
                # "deck_d": f"{cards}" ???
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")
        

@router.websocket("/ws/cambio_de_turno")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
                player = schemas.PlayerBase(**data)
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "player_id": f"{player.player_id}"
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")
        
        
@router.websocket("/ws/jugador_salteo_turno")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
                player = schemas.PlayerBase(**data)
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "player_id": f"{player.player_id}"
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")
        
        
@router.websocket("/ws/partida_termino")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            try:
                game = schemas.GameBase(**data)
                player = schemas.PlayerBase(**data)
            except Exception as e:
                await websocket.send_json({"error": str(e)})
                continue
            
            response =  {
                "game_id": f"{game.game_id}",
                "state": f"{game.state}",
                "player_id": f"{player.player_id}"
            }
            await websocket.send_json(response)
    except WebSocketDisconnect:
        print("Cliente desconectado")