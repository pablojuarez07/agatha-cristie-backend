import pytest
from datetime import date
from app.tests.test_database import TestingSessionLocal, db_session
from app.models import Base, Player, Secret, Card
from app.game.services import GameService
from app.player.services import PlayerService


# --- Datos de prueba originales ---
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


# --- Datos de prueba para secrets ---
def create_test_secrets_for_game(game_id: int | None = 1):
    """Crea secrets de prueba para una partida (game) - 16 secretos como en el juego real."""
    return [
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Asesino"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Complice"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #1"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #2"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #3"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #4"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #5"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #7"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #8"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #9"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #10"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #11"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #12"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #13"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="Secreto #14"),
    ]


# --- Tests originales ---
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


# --- Tests para give_secrets ---
@pytest.mark.parametrize("db_session", [create_test_secrets_for_game], indirect=True)
def test_give_secrets_to_murderer(db_session):
    """Asesino recibe 1 secreto de Asesino + 2 secretos normales = 3 secretos total"""
    # Crear jugador asesino
    player = Player(
        game_id=1,
        name="Asesino",
        birthday=date(2000, 1, 1),
        avatar="avatar.png",
        murderer=True,
        accomplice=False,
    )
    db_session.add(player)
    db_session.commit()

    service = GameService(db_session)

    # Asignar secretos al asesino
    assigned_secrets = service.give_secrets(partida_id=1, jugador_id=player.player_id, amount=3)

    # Verificar que se asignaron exactamente 3 secretos
    assert len(assigned_secrets) == 3
    
    # Verificar que el asesino recibió el secreto de "Asesino"
    asesino_secret = next((s for s in assigned_secrets if s.description == "Asesino"), None)
    assert asesino_secret is not None
    assert asesino_secret.player_id == player.player_id
    
    # Verificar que recibió 2 secretos adicionales
    otros_secretos = [s for s in assigned_secrets if s.description != "Asesino"]
    assert len(otros_secretos) == 2


@pytest.mark.parametrize("db_session", [create_test_secrets_for_game], indirect=True)
def test_give_secrets_to_accomplice(db_session):
    """Cómplice recibe 1 secreto de Complice + 2 secretos normales = 3 secretos total"""
    # Crear jugador cómplice
    player = Player(
        game_id=1,
        name="Cómplice",
        birthday=date(2000, 1, 1),
        avatar="avatar.png",
        murderer=False,
        accomplice=True,
    )
    db_session.add(player)
    db_session.commit()

    service = GameService(db_session)

    # Asignar secretos al cómplice
    assigned_secrets = service.give_secrets(partida_id=1, jugador_id=player.player_id, amount=3)

    # Verificar que se asignaron exactamente 3 secretos
    assert len(assigned_secrets) == 3
    
    # Verificar que el cómplice recibió el secreto de "Complice"
    complice_secret = next((s for s in assigned_secrets if s.description == "Complice"), None)
    assert complice_secret is not None
    assert complice_secret.player_id == player.player_id
    
    # Verificar que recibió 2 secretos adicionales
    otros_secretos = [s for s in assigned_secrets if s.description != "Complice"]
    assert len(otros_secretos) == 2


@pytest.mark.parametrize("db_session", [create_test_secrets_for_game], indirect=True)
def test_give_secrets_to_normal_player(db_session):
    """Jugador normal recibe 3 secretos normales"""
    # Crear jugador normal
    player = Player(
        game_id=1,
        name="Jugador Normal",
        birthday=date(2000, 1, 1),
        avatar="avatar.png",
        murderer=False,
        accomplice=False,
    )
    db_session.add(player)
    db_session.commit()

    service = GameService(db_session)

    # Asignar secretos al jugador normal
    assigned_secrets = service.give_secrets(partida_id=1, jugador_id=player.player_id, amount=3)

    # Verificar que se asignaron exactamente 3 secretos
    assert len(assigned_secrets) == 3
    
    # Verificar que son secretos normales (no Asesino ni Complice)
    for secret in assigned_secrets:
        assert secret.description not in ["Asesino", "Complice"]
        assert secret.player_id == player.player_id


@pytest.mark.parametrize("db_session", [create_test_secrets_for_game], indirect=True)
def test_give_secrets_always_three(db_session):
    """SIEMPRE se asignan 3 secretos por jugador al iniciar la partida"""
    # Crear múltiples jugadores con diferentes roles
    players = [
        Player(game_id=1, name="Asesino", birthday=date(2000, 1, 1), avatar="a1.png", murderer=True, accomplice=False),
        Player(game_id=1, name="Cómplice", birthday=date(2000, 1, 1), avatar="a2.png", murderer=False, accomplice=True),
        Player(game_id=1, name="Normal1", birthday=date(2000, 1, 1), avatar="a3.png", murderer=False, accomplice=False),
        Player(game_id=1, name="Normal2", birthday=date(2000, 1, 1), avatar="a4.png", murderer=False, accomplice=False),
    ]
    
    for player in players:
        db_session.add(player)
    db_session.commit()

    service = GameService(db_session)

    # Asignar secretos a cada jugador - SIEMPRE 3
    for player in players:
        assigned_secrets = service.give_secrets(partida_id=1, jugador_id=player.player_id, amount=3)
        
        # VERIFICACIÓN PRINCIPAL: SIEMPRE 3 SECRETOS
        assert len(assigned_secrets) == 3, f"Jugador {player.name} no recibió 3 secretos"
        
        # Verificaciones específicas por rol
        if player.murderer:
            asesino_secret = next((s for s in assigned_secrets if s.description == "Asesino"), None)
            assert asesino_secret is not None
        elif player.accomplice:
            complice_secret = next((s for s in assigned_secrets if s.description == "Complice"), None)
            assert complice_secret is not None


@pytest.mark.parametrize("db_session", [create_test_secrets_for_game], indirect=True)
def test_give_secrets_sequential_assignment(db_session):
    """Asignación secuencial a múltiples jugadores - todos reciben 3 secretos"""
    # Crear jugadores
    players = [
        Player(game_id=1, name=f"Jugador {i}", birthday=date(2000, 1, 1), avatar=f"a{i}.png",
               murderer=(i == 0), accomplice=(i == 1))
        for i in range(4)
    ]
    
    for player in players:
        db_session.add(player)
    db_session.commit()

    service = GameService(db_session)

    # Asignar secretos secuencialmente a todos los jugadores
    for player in players:
        assigned_secrets = service.give_secrets(partida_id=1, jugador_id=player.player_id, amount=3)
        
        # VERIFICACIÓN: SIEMPRE 3 SECRETOS
        assert len(assigned_secrets) == 3


@pytest.mark.parametrize("db_session", [create_test_secrets_for_game], indirect=True)
def test_give_secrets_roles_assigned_correctly(db_session):
    """Verifica que los roles se asignan correctamente"""
    # Crear jugadores con roles específicos
    asesino = Player(game_id=1, name="Asesino", birthday=date(2000, 1, 1), avatar="a1.png", murderer=True, accomplice=False)
    complice = Player(game_id=1, name="Cómplice", birthday=date(2000, 1, 1), avatar="a2.png", murderer=False, accomplice=True)
    normal = Player(game_id=1, name="Normal", birthday=date(2000, 1, 1), avatar="a3.png", murderer=False, accomplice=False)
    
    for player in [asesino, complice, normal]:
        db_session.add(player)
    db_session.commit()

    service = GameService(db_session)

    # Asignar secretos
    secretos_asesino = service.give_secrets(partida_id=1, jugador_id=asesino.player_id, amount=3)
    secretos_complice = service.give_secrets(partida_id=1, jugador_id=complice.player_id, amount=3)
    secretos_normal = service.give_secrets(partida_id=1, jugador_id=normal.player_id, amount=3)

    # Verificar que todos reciben 3 secretos
    assert len(secretos_asesino) == 3
    assert len(secretos_complice) == 3
    assert len(secretos_normal) == 3

    # Verificar roles específicos
    assert any(s.description == "Asesino" for s in secretos_asesino)
    assert any(s.description == "Complice" for s in secretos_complice)
    assert not any(s.description in ["Asesino", "Complice"] for s in secretos_normal)