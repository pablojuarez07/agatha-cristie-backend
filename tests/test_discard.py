import requests
import json

BASE_URL = "http://localhost:8000"

#Para usar este test corroborar que la base de datos está vacía o no tiene conflictos con los IDs usados en el test.

def test_completo():
    print("=== INICIANDO PRUEBAS DEL BACKEND ===\n")
    
    # 1. Verificar que el servidor está corriendo
    try:
        response = requests.get(f"{BASE_URL}/")
        print("✅ Servidor funcionando")
        print(f"Respuesta: {response.json()}\n")
    except:
        print("❌ Servidor no está corriendo")
        return
    
    # 2. Crear partida de prueba (usando el endpoint nuevo)
    partida_data = {
        "game": {
            "state": "waiting",
            "max_players": 6,
            "min_players": 4
        },
        "player": {
            "name": "JugadorPrueba",
            "birthday": "1990-01-01",
            "avatar": "avatar1"
        }
    }
    ws_id = "123"  # Puede ser cualquier string/numero

    try:
        response = requests.post(f"{BASE_URL}/crear_partida/{ws_id}", json=partida_data)
        print("✅ Partida creada")
        partida_creada = response.json()
        print(f"Partida creada: {json.dumps(partida_creada, indent=2)}\n")
        player_id = partida_creada["player_id"]
        game_id = partida_creada["game_id"]
    except Exception as e:
        print(f"❌ Error creando partida: {e}")
        return
    
    # 3. Crear cartas de prueba
    try:
        response = requests.post(f"{BASE_URL}/crear_carta_prueba")
        print("✅ Cartas de prueba creadas")
    except Exception as e:
        print(f"❌ Error creando cartas: {e}")
    
    # 4. Obtener mano del jugador (ANTES de descartar)
    try:
        response = requests.get(f"{BASE_URL}/jugador/{player_id}/partida/{game_id}/mano")
        mano_inicial = response.json()
        print("✅ Mano inicial obtenida")
        print(f"Mano inicial: {json.dumps(mano_inicial, indent=2)}\n")
    except Exception as e:
        print(f"❌ Error obteniendo mano inicial: {e}")
    
    # 5. Descartar cartas (usando los IDs de las cartas de prueba: 2, 3, 4)
    discard_data = {
        "player_id": 1,  # Las cartas de prueba están asociadas al player_id=2, game_id=3
        "game_id": 1,
        "card_ids": [2, 3]  # Descarta las primeras 2 cartas de prueba
    }
    
    try:
        response = requests.put(f"{BASE_URL}/descartar", json=discard_data)
        resultado_descarte = response.json()
        print("✅ Cartas descartadas")
        print(f"Resultado del descarte: {json.dumps(resultado_descarte, indent=2)}\n")
    except Exception as e:
        print(f"❌ Error descartando cartas: {e}")
    
    # 6. Obtener mano del jugador (DESPUÉS de descartar)
    try:
        response = requests.get(f"{BASE_URL}/jugador/1/partida/1/mano")
        mano_final = response.json()
        print("✅ Mano final obtenida")
        print(f"Mano final: {json.dumps(mano_final, indent=2)}\n")
    except Exception as e:
        print(f"❌ Error obteniendo mano final: {e}")
    
    print("=== PRUEBAS COMPLETADAS ===")

if __name__ == "__main__":
    test_completo()