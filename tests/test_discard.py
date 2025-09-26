from fastapi.testclient import TestClient
from unittest.mock import patch
from main import app

client = TestClient(app)

def test_descartar_cartas_mockeado():
    # Datos de entrada simulados
    discard_data = {
        "player_id": 1,
        "game_id": 1,
        "card_ids": [2, 3]
    }
    # Respuesta simulada de la lógica de descarte
    mock_response = {
        "msg": "Cartas descartadas correctamente",
        "player_id": 1,
        "game_id": 1,
        "discarded_cards": [2, 3]
    }

    # Mockea la función que realmente hace el trabajo con la base de datos
    with patch("app.crud.discard_cards_logic", return_value=mock_response) as mock_logic:
        response = client.put("/descartar", json=discard_data)
        assert response.status_code == 200
        data = response.json()
        assert data == mock_response
        # Verifica que la función fue llamada con los datos correctos
        mock_logic.assert_called_once()