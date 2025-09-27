import pytest
from app.tests.test_database import TestingSessionLocal, db_session
from app.models import Base, Card
from app.game.services import GameService
from app.player.services import PlayerService


# --- Datos de prueba ---
def create_test_cards(game_id: int | None = 1, player_id: int | None = None):
    """Crea cartas de prueba para una partida (game)."""
    return [
        Card(
            game_id=game_id,
            player_id=player_id,
            card_type="attack",
            description="Ataque básico",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=player_id,
            card_type="defense",
            description="Escudo mágico",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="special",
            description="Roba dos cartas",
            discarded=False,
        ),
        Card(
            game_id=game_id,
            player_id=None,
            card_type="attack",
            description="Espadazo fuerte",
            discarded=True,  
        ),
    ]


# --- Tests ---
@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_remaining_cards(db_session):
    service = GameService(db_session)

    remaining = service.remaining_cards(partida_id=1)

    assert remaining == 3


@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_give_normal_card(db_session):
    service = GameService(db_session)

    stolen = service.give_normal_card(partida_id=1, jugador_id=42, amount=1)

    assert len(stolen) == 1
    assert stolen[0].player_id == 42

    
    remaining = service.remaining_cards(partida_id=1)
    assert remaining == 2


@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_give_multiple_cards(db_session):
    service = GameService(db_session)

    stolen = service.give_normal_card(partida_id=1, jugador_id=99, amount=3)


    assert len(stolen) == 3
    assert all(c.player_id == 99 for c in stolen)
    
    remaining = service.remaining_cards(partida_id=1)
    assert remaining == 0


@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_player_hand_count(db_session):
    
    service_player = PlayerService(db_session)
    service_game = GameService(db_session)

    stolen = service_game.give_normal_card(partida_id=1, jugador_id=99, amount=3)


    assert len(stolen) == 3
    assert all(c.player_id == 99 for c in stolen)
    

    player_hand = service_player.player_hand_count(partida_id=1, jugador_id=99)

    assert player_hand == 3 
