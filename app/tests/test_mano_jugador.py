import requests
import time

# Configuración
BASE_URL = "http://localhost:8000"

def test_mano_jugador():
    """Test simple para el endpoint /jugador/mano/{player_id}/{game_id}"""
    print("=== TEST SIMPLE - MANO DEL JUGADOR ===")
    print()
    
    # Verificar que el servidor esta corriendo
    try:
        test_response = requests.get(f"{BASE_URL}/", timeout=5)
        if test_response.status_code != 200:
            print("Error: Servidor no responde correctamente")
            return
    except requests.exceptions.ConnectionError:
        print("Error: No se puede conectar al servidor")
        print("Asegurate de ejecutar primero: uvicorn app.main:app --reload")
        return
    except Exception as e:
        print(f"Error inesperado: {e}")
        return
    
    print("Servidor detectado, iniciando tests...")
    print()
    
    # 1. Primero crear datos de prueba si no existen
    print("1. Creando datos de prueba...")
    
    # Crear partida de prueba
    partida_data = {
        "game_id": 1,
        "state": "waiting", 
        "max_players": 6,
        "min_players": 4,
    }
    
    try:
        response = requests.post(f"{BASE_URL}/crear_partida", json=partida_data)
        if response.status_code in [200, 201]:
            print("Partida de prueba creada")
        else:
            print("Partida puede que ya exista")
    except Exception as e:
        print(f"Error creando partida: {e}")
    
    # Pequeña pausa para asegurar que se creo la partida
    time.sleep(1)
    
    # Crear jugador de prueba
    jugador_data = {
        "game_id": 1,
        "name": "JugadorTest",
        "avatar": "test",
        "murderer": False
    }
    
    try:
        response = requests.post(f"{BASE_URL}/crear_jugador", json=jugador_data)
        if response.status_code in [200, 201]:
            print("Jugador de prueba creado")
        else:
            print("Jugador puede que ya exista")
    except Exception as e:
        print(f"Error creando jugador: {e}")
    
    print("\n2. Probando endpoint /jugador/{player_id}/partida/{game_id}/mano")
    
    # Caso 1: Jugador y partida que existen
    print("\nCaso 1: Jugador y partida existentes")
    try:
        response = requests.get(f"{BASE_URL}/jugador/1/partida/1/mano")
        print(f"Status Code: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print(f"Exito - Jugador {data['player_id']} en partida {data['game_id']}")
            print(f"Cartas en mano: {len(data['hand'])}")
            
            for i, carta in enumerate(data['hand']):
                print(f"   Carta {i+1}: {carta['card_type']} - {carta['description']}")
        else:
            print(f"Error: {response.text}")
    except Exception as e:
        print(f"Error en caso 1: {e}")
    
    # Caso 2: Jugador que NO existe
    print("\nCaso 2: Jugador que no existe")
    try:
        response = requests.get(f"{BASE_URL}/jugador/999/partida/1/mano")
        print(f"Status Code: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print(f"Exito - Jugador {data['player_id']} en partida {data['game_id']}")
            print(f"Cartas en mano: {len(data['hand'])}")
        else:
            print(f"Error: {response.text}")
    except Exception as e:
        print(f"Error en caso 2: {e}")
    
    # Caso 3: Partida que NO existe  
    print("\nCaso 3: Partida que no existe")
    try:
        response = requests.get(f"{BASE_URL}/jugador/1/partida/999/mano")
        print(f"Status Code: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            print(f"Exito - Jugador {data['player_id']} en partida {data['game_id']}")
            print(f"Cartas en mano: {len(data['hand'])}")
        else:
            print(f"Error: {response.text}")
    except Exception as e:
        print(f"Error en caso 3: {e}")
    
    print("\n3. Resumen final")
    print("Si todos los casos retornan status 200, el endpoint funciona")
    print("La mano puede estar vacia si no hay cartas asignadas al jugador")

if __name__ == "__main__":
    test_mano_jugador()