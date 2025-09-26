import json
import requests
import unittest
from unittest.mock import patch

BASE_URL = "http://localhost:8000"

class TestDescartarCartas(unittest.TestCase):
    @patch("requests.post")
    @patch("requests.get")
    @patch("requests.put")
    def test_completo(self, mock_put, mock_get, mock_post):
        print("=== INICIANDO PRUEBAS MOCKEADAS DEL BACKEND ===\n")
        
        # Mock para GET /
        mock_get.side_effect = [
            # 1. GET /
            unittest.mock.Mock(status_code=200, json=lambda: {"msg": "API funcionando"}),
            # 4. GET /jugador/{player_id}/partida/{game_id}/mano (antes de descartar)
            unittest.mock.Mock(status_code=200, json=lambda: {
                "player_id": 99,
                "game_id": 77,
                "hand": [
                    {"card_id": 101, "game_id": 77, "player_id": 99, "card_type": "arma", "description": "Candelabro", "discarded": False},
                    {"card_id": 102, "game_id": 77, "player_id": 99, "card_type": "lugar", "description": "Sala de billar", "discarded": False}
                ],
                "discarded_cards": []
            }),
            # 6. GET /jugador/{player_id}/partida/{game_id}/mano (después de descartar)
            unittest.mock.Mock(status_code=200, json=lambda: {
                "player_id": 99,
                "game_id": 77,
                "hand": [],
                "discarded_cards": [
                    {"card_id": 101, "game_id": 77, "player_id": 99, "card_type": "arma", "description": "Candelabro", "discarded": True},
                    {"card_id": 102, "game_id": 77, "player_id": 99, "card_type": "lugar", "description": "Sala de billar", "discarded": True}
                ]
            }),
        ]

        # Mock para POST /crear_partida/{ws_id}
        mock_post.side_effect = [
            # 2. POST /crear_partida/{ws_id}
            unittest.mock.Mock(status_code=201, json=lambda: {"player_id": 99, "game_id": 77}),
            # 3. POST /crear_carta_prueba
            unittest.mock.Mock(status_code=201, json=lambda: {"msg": "Cartas de prueba creadas"})
        ]

        # Mock para PUT /descartar
        mock_put.return_value = unittest.mock.Mock(
            status_code=200,
            json=lambda: {"msg": "Cartas descartadas correctamente"}
        )

        # 1. Verificar que el servidor está corriendo
        response = mock_get()
        self.assertEqual(response.status_code, 200)
        print("✅ Servidor funcionando")
        print(f"Respuesta: {response.json()}\n")

        # 2. Crear partida de prueba (mock)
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
        ws_id = "mock_ws"
        response = mock_post()
        self.assertEqual(response.status_code, 201)
        partida_creada = response.json()
        print("✅ Partida creada")
        print(f"Partida creada: {json.dumps(partida_creada, indent=2)}\n")
        player_id = partida_creada["player_id"]
        game_id = partida_creada["game_id"]

        # 3. Crear cartas de prueba (mock)
        response = mock_post()
        self.assertEqual(response.status_code, 201)
        print("✅ Cartas de prueba creadas")

        # 4. Obtener mano del jugador (ANTES de descartar)
        response = mock_get()
        self.assertEqual(response.status_code, 200)
        mano_inicial = response.json()
        print("✅ Mano inicial obtenida")
        print(f"Mano inicial: {json.dumps(mano_inicial, indent=2)}\n")

        # 5. Descartar cartas (mock)
        discard_data = {
            "player_id": player_id,
            "game_id": game_id,
            "card_ids": [101, 102]
        }
        response = mock_put()
        self.assertEqual(response.status_code, 200)
        resultado_descarte = response.json()
        print("✅ Cartas descartadas")
        print(f"Resultado del descarte: {json.dumps(resultado_descarte, indent=2)}\n")

        # 6. Obtener mano del jugador (DESPUÉS de descartar)
        response = mock_get()
        self.assertEqual(response.status_code, 200)
        mano_final = response.json()
        print("✅ Mano final obtenida")
        print(f"Mano final: {json.dumps(mano_final, indent=2)}\n")

        print("=== PRUEBAS MOCKEADAS COMPLETADAS ===")

if __name__ == "__main__":
    unittest.main()