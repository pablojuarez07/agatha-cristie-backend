from typing import Dict, List
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models import Secret, Card, Sets

# --- Handlers de detectives ---

async def handle_hercule_poirot(detective_set: Sets, cards: List[Card], play_data: Dict, db: Session) -> Dict:
    player_id = detective_set.player_id
    game_id = detective_set.game_id

    secret_id = play_data.get("secret_id")
    if not secret_id:
        raise HTTPException(status_code=400, detail="Hercule Poirot requiere elegir secreto")

    secret = db.query(Secret).filter(
        Secret.secret_id == secret_id,
        Secret.game_id == game_id
    ).first()
    if not secret:
        raise HTTPException(status_code=404, detail="Secreto no encontrado")

    secret.revealed = True
    return {
        "message": f"Revelaste el secreto {secret_id}",
        "event_executed": "hercule_poirot_reveal_secret",
        "game_id": game_id,
        "player_id": player_id,
        "additional_data": {
            "secret_id": secret_id,
            "secret_description": secret.description,
            "set_id": detective_set.set_id
        }
    }

async def handle_miss_marple(detective_set: Sets, cards: List[Card], play_data: Dict, db: Session) -> Dict:
    # Según tu regla: Miss Marple revela un secreto elegido (choose_secret)
    player_id = detective_set.player_id
    game_id = detective_set.game_id

    secret_id = play_data.get("secret_id")
    if not secret_id:
        raise HTTPException(status_code=400, detail="Miss Marple requiere elegir secreto")

    secret = db.query(Secret).filter(
        Secret.secret_id == secret_id,
        Secret.game_id == game_id
    ).first()
    if not secret:
        raise HTTPException(status_code=404, detail="Secreto no encontrado")

    secret.revealed = True
    return {
        "message": f"Revelaste el secreto {secret_id}",
        "event_executed": "miss_marple_reveal_secret",
        "game_id": game_id,
        "player_id": player_id,
        "additional_data": {
            "secret_id": secret_id,
            "secret_description": secret.description,
            "set_id": detective_set.set_id
        }
    }

async def handle_parker_pyne(detective_set: Sets, cards: List[Card], play_data: Dict, db: Session) -> Dict:
    player_id = detective_set.player_id
    game_id = detective_set.game_id
    secret_id = play_data.get("secret_id")
    
    if not secret_id:
        raise HTTPException(status_code=400, detail="Parker Pyne requiere elegir secreto")

    secret = db.query(Secret).filter(
        Secret.secret_id == secret_id,
        Secret.game_id == game_id,
        Secret.revealed == True
    ).first()
    
    if not secret:
        raise HTTPException(status_code=404, detail="Secreto no encontrado o no revelado")

    secret.revealed = False
    
    return {
        "message": f"Ocultaste el secreto {secret_id}",
        "event_executed": "parker_pyne_hide_secret",
        "game_id": game_id,
        "player_id": player_id,
        "additional_data": {
            "secret_id": secret_id,
            "set_id": detective_set.set_id
        }
    }
    

# Placeholder genérico (para detectives aún no implementados)
async def handle_not_implemented(detective_set: Sets, cards: List[Card], play_data: Dict, db: Session) -> Dict:
    detective_type = detective_set.detective_type
    return {
        "message": f"Set de {detective_type} jugado",
        "event_executed": f"{str(detective_type).lower().replace(' ', '_')}_action",
        "game_id": detective_set.game_id,
        "player_id": detective_set.player_id,
        "additional_data": {
            "set_id": detective_set.set_id,
            "detective_type": detective_type,
            "note": "Efecto pendiente de implementación"
        }
    }

# Dispatcher: soporta nombre y código
DETECTIVE_HANDLERS = {
    "7": handle_hercule_poirot,
    "Hercule Poirot": handle_hercule_poirot,
    "8": handle_miss_marple,
    "Miss Marple": handle_miss_marple,
    "10": handle_parker_pyne,
    "Parker Pyne": handle_parker_pyne,
    "12": handle_not_implemented,
    "Tommy Beresford": handle_not_implemented,
    "11": handle_not_implemented,
    "Lady Eileen Brent": handle_not_implemented,
    "13": handle_not_implemented,
    "Tuppence Beresford": handle_not_implemented,
    "9": handle_not_implemented,
    "Mr Satterthwaite": handle_not_implemented
}

