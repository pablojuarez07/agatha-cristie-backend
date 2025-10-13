import pytest
from datetime import date
from app.tests.test_database import TestingSessionLocal, db_session
from app.models import Base, Player, Secret, Card, Deck
from app.game.services import GameService
from app.player.services import PlayerService
from types import SimpleNamespace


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
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="3"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="4"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
        Secret(game_id=game_id, player_id=None, card_type="Secreto", description="6"),
    ]


# --- Tests originales ---
@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_remaining_cards(db_session):
    service = GameService(db_session)

    # Inicializa el mazo regular (Deck) a partir de las cartas elegibles
    db_session.query(Deck).filter(Deck.game_id == 1).delete(synchronize_session=False)
    available = (
        db_session.query(Card)
        .filter(Card.game_id == 1, Card.player_id.is_(None), Card.discarded.is_(False))
        .all()
    )
    for i, c in enumerate(available, start=1):
        db_session.add(Deck(
            game_id=1,
            card_id=c.card_id,
            position_regular=i,
            discarded=False,
            taken=False,
            draft=False
        ))
    db_session.commit()

    remaining = service.remaining_cards(partida_id=1)
    assert remaining == 3


@pytest.mark.parametrize("db_session", [create_test_cards], indirect=True)
def test_give_normal_card(db_session):
    service = GameService(db_session)

    # Inicializa el mazo regular (Deck) a partir de las cartas elegibles
    db_session.query(Deck).filter(Deck.game_id == 1).delete(synchronize_session=False)
    available = (
        db_session.query(Card)
        .filter(Card.game_id == 1, Card.player_id.is_(None), Card.discarded.is_(False))
        .all()
    )
    for i, c in enumerate(available, start=1):
        db_session.add(Deck(
            game_id=1,
            card_id=c.card_id,
            position_regular=i,
            discarded=False,
            taken=False,
            draft=False
        ))
    db_session.commit()

    initial_remaining = service.remaining_cards(partida_id=1)

    stolen = service.give_normal_card(partida_id=1, jugador_id=42, amount=1)
    assert len(stolen) == 1
    assert stolen[0].player_id == 42

    # Marcar en Deck la(s) carta(s) robada(s) como tomadas
    stolen_ids = [c.card_id for c in stolen]
    rows = db_session.query(Deck).filter(Deck.game_id == 1, Deck.card_id.in_(stolen_ids)).all()
    for d in rows:
        d.taken = True
        d.position_regular = None
    db_session.commit()

    remaining = service.remaining_cards(partida_id=1)
    assert remaining == initial_remaining - len(stolen)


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
    asesino_secret = next((s for s in assigned_secrets if s.description == "3"), None)
    assert asesino_secret is not None
    assert asesino_secret.player_id == player.player_id
    
    # Verificar que recibió 2 secretos adicionales
    otros_secretos = [s for s in assigned_secrets if s.description != "3"]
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
    complice_secret = next((s for s in assigned_secrets if s.description == "4"), None)
    assert complice_secret is not None
    assert complice_secret.player_id == player.player_id
    
    # Verificar que recibió 2 secretos adicionales
    otros_secretos = [s for s in assigned_secrets if s.description != "4"]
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
            asesino_secret = next((s for s in assigned_secrets if s.description == "3"), None)
            assert asesino_secret is not None
        elif player.accomplice:
            complice_secret = next((s for s in assigned_secrets if s.description == "4"), None)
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
    assert any(s.description == "3" for s in secretos_asesino)
    assert any(s.description == "4" for s in secretos_complice)
    assert not any(s.description in ["3", "4"] for s in secretos_normal)


def create_no_cards(game_id: int | None = 1, player_id: int | None = None):
    return []


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_steal_cards_assigns_and_returns_full_hand(db_session):
    service = GameService(db_session)

    # Cartas: 2 disponibles, 1 ya en mano del jugador, 1 descartada
    c1 = Card(game_id=1, player_id=None, card_type="attack", description="C1", discarded=False)
    c2 = Card(game_id=1, player_id=None, card_type="defense", description="C2", discarded=False)
    c3 = Card(game_id=1, player_id=7, card_type="special", description="PRE_EXIST", discarded=False)
    c4 = Card(game_id=1, player_id=None, card_type="attack", description="DISCARDED", discarded=True)
    db_session.add_all([c1, c2, c3, c4])
    db_session.commit()

    # Robar c1 y c2
    stolen_input = [SimpleNamespace(card_id=c1.card_id), SimpleNamespace(card_id=c2.card_id)]
    result = service.steal_cards(partida_id=1, jugador_id=7, stolen_cards=stolen_input)

    # Debe devolver TODA la mano del jugador (c3 preexistente + c1, c2)
    ids = {c.card_id for c in result}
    assert ids == {c1.card_id, c2.card_id, c3.card_id}
    assert all(c.player_id == 7 for c in result)
    # Persistencia
    db_session.refresh(c1); db_session.refresh(c2)
    assert c1.player_id == 7 and c2.player_id == 7


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_steal_cards_deduplicates_ids(db_session):
    service = GameService(db_session)

    x = Card(game_id=1, player_id=None, card_type="attack", description="X", discarded=False)
    y = Card(game_id=1, player_id=5, card_type="attack", description="Y_PRE", discarded=False)
    db_session.add_all([x, y]); db_session.commit()

    # Pasar el mismo id dos veces
    stolen_input = [SimpleNamespace(card_id=x.card_id), SimpleNamespace(card_id=x.card_id)]
    result = service.steal_cards(partida_id=1, jugador_id=5, stolen_cards=stolen_input)

    # Mano completa: X recién asignada + Y preexistente (sin duplicados)
    ids = sorted(c.card_id for c in result)
    assert ids == sorted([x.card_id, y.card_id])
    db_session.refresh(x)
    assert x.player_id == 5


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_steal_cards_ignores_non_eligible(db_session):
    service = GameService(db_session)

    taken = Card(game_id=1, player_id=9, card_type="attack", description="TAKEN", discarded=False)
    disc = Card(game_id=1, player_id=None, card_type="attack", description="DISCARDED", discarded=True)
    db_session.add_all([taken, disc]); db_session.commit()

    # Intentar robar cartas no elegibles -> no cambia nada, mano del jugador sigue vacía
    stolen_input = [SimpleNamespace(card_id=taken.card_id), SimpleNamespace(card_id=disc.card_id)]
    result = service.steal_cards(partida_id=1, jugador_id=7, stolen_cards=stolen_input)

    assert result == []  # mano del jugador 7 sigue vacía
    db_session.refresh(taken); db_session.refresh(disc)
    assert taken.player_id == 9 and disc.player_id is None


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_steal_cards_empty_input_returns_empty(db_session):
    service = GameService(db_session)
    # Sin input no hace nada ni consulta
    result = service.steal_cards(partida_id=1, jugador_id=7, stolen_cards=[])
    assert result == []


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_give_normal_card_more_than_available(db_session):
    service = GameService(db_session)
    # Solo 2 cartas disponibles
    a = Card(game_id=1, player_id=None, card_type="attack", description="A", discarded=False)
    b = Card(game_id=1, player_id=None, card_type="defense", description="B", discarded=False)
    db_session.add_all([a, b]); db_session.commit()

    stolen = service.give_normal_card(partida_id=1, jugador_id=10, amount=5)
    assert len(stolen) == 2
    assert all(c.player_id == 10 for c in stolen)

    remaining = service.remaining_cards(partida_id=1)
    assert remaining == 0


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_remaining_cards_empty(db_session):
    service = GameService(db_session)
    assert service.remaining_cards(partida_id=1) == 0


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_give_secrets_no_special_for_murderer(db_session):
    # Jugador asesino pero no existe secreto "3" en el pool
    asesino = Player(game_id=1, name="Asesino", birthday=date(2000,1,1), avatar="a.png", murderer=True, accomplice=False)
    db_session.add(asesino); db_session.commit()

    # Solo secretos "normales" (sin "3" ni "4")
    secs = [
        Secret(game_id=1, player_id=None, card_type="Secreto", description="N1"),
        Secret(game_id=1, player_id=None, card_type="Secreto", description="N2"),
        Secret(game_id=1, player_id=None, card_type="Secreto", description="N3"),
        Secret(game_id=1, player_id=None, card_type="Secreto", description="N4"),
    ]
    db_session.add_all(secs); db_session.commit()

    service = GameService(db_session)
    assigned = service.give_secrets(partida_id=1, jugador_id=asesino.player_id, amount=3)

    assert len(assigned) == 3
    # No hay "3" disponible, así que no debe aparecer
    assert all(s.description != "3" for s in assigned)
    assert all(s.player_id == asesino.player_id for s in assigned)


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_give_secrets_insufficient_pool(db_session):
    # Jugador normal
    p = Player(game_id=1, name="Normal", birthday=date(2000,1,1), avatar="n.png", murderer=False, accomplice=False)
    db_session.add(p); db_session.commit()

    # Solo 2 secretos disponibles
    secs = [
        Secret(game_id=1, player_id=None, card_type="Secreto", description="S1"),
        Secret(game_id=1, player_id=None, card_type="Secreto", description="S2"),
    ]
    db_session.add_all(secs); db_session.commit()

    service = GameService(db_session)
    assigned = service.give_secrets(partida_id=1, jugador_id=p.player_id, amount=3)

    # La lógica actual garantiza siempre 3 secretos (pueden repetirse)
    assert len(assigned) == 3
    assert all(s.player_id == p.player_id for s in assigned)


@pytest.mark.parametrize("db_session", [create_no_cards], indirect=True)
def test_steal_cards_ignores_other_game_cards(db_session):
    service = GameService(db_session)

    # Carta de otra partida
    other = Card(game_id=2, player_id=None, card_type="attack", description="OTHER_GAME", discarded=False)
    # Carta de esta partida
    local = Card(game_id=1, player_id=None, card_type="attack", description="LOCAL", discarded=False)
    db_session.add_all([other, local]); db_session.commit()

    stolen_input = [SimpleNamespace(card_id=other.card_id), SimpleNamespace(card_id=local.card_id)]
    result = service.steal_cards(partida_id=1, jugador_id=77, stolen_cards=stolen_input)

    # Solo debe asignar la carta del game_id=1
    assert len(result) == 1
    assert result[0].card_id == local.card_id
    assert result[0].player_id == 77

    db_session.refresh(other); db_session.refresh(local)
    assert other.player_id is None
    assert local.player_id == 77