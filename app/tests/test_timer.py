import asyncio
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.crud as crud
from app.models import Game, Player, Turn
from app.database import Base


@pytest.fixture
def db(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr("app.database.SessionLocal", TestingSessionLocal, raising=False)
    monkeypatch.setattr("app.crud.SessionLocal", TestingSessionLocal, raising=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def _setup_game(db, n_players=2):
    game = Game(state="in_progress", max_players=6, min_players=2, host_id=None, turn_player_id=None)
    db.add(game)
    db.flush()
    players = []
    for i in range(n_players):
        p = Player(
            game_id=game.game_id,
            name=f"P{i+1}",
            birthday=date(1990, 1, 1),
            avatar="",
            murderer=False,
            accomplice=False,
            social_disgrace=False,
        )
        db.add(p)
        db.flush()
        players.append(p)
    for idx, p in enumerate(players, start=1):
        db.add(Turn(game_id=game.game_id, player_id=p.player_id, turn_number=idx))
    db.commit()
    game.turn_player_id = players[0].player_id
    db.commit()
    return game, players


async def _cancel_all_timers():
    for row in list(crud.TURN_TIMERS.values()):
        task = row.get("task")
        if task and not task.done():
            task.cancel()
    crud.TURN_TIMERS.clear()
    crud.TURN_EPOCH.clear()
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_next_turn_sequence_three_players(db):
    game, players = _setup_game(db, 3)

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        await crud.next_turn_logic(game.game_id, db)
        g1 = db.query(Game).filter(Game.game_id == game.game_id).first()
        assert g1.turn_player_id == players[1].player_id

        await crud.next_turn_logic(game.game_id, db)
        g2 = db.query(Game).filter(Game.game_id == game.game_id).first()
        assert g2.turn_player_id == players[2].player_id

        await crud.next_turn_logic(game.game_id, db)
        g3 = db.query(Game).filter(Game.game_id == game.game_id).first()
        assert g3.turn_player_id == players[0].player_id

        cambios = [c for c in b.await_args_list if c.args[0].get("titulo") == "cambio_de_turno"]
        assert len(cambios) >= 3
        seq = [c.args[0]["datos"]["new_turn_player_id"] for c in cambios[:3]]
        assert seq == [players[1].player_id, players[2].player_id, players[0].player_id]


@pytest.mark.asyncio
async def test_next_turn_broadcast_payload_has_minimal_keys(db):
    game, players = _setup_game(db, 2)

    with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
        await crud.next_turn_logic(game.game_id, db)
        cambios = [c for c in b.await_args_list if c.args[0].get("titulo") == "cambio_de_turno"]
        assert len(cambios) >= 1
        payload = cambios[-1].args[0]
        assert "titulo" in payload and payload["titulo"] == "cambio_de_turno"
        assert "datos" in payload and isinstance(payload["datos"], dict)
        datos = payload["datos"]
        assert "game_id" in datos and datos["game_id"] == game.game_id
        assert "new_turn_player_id" in datos and isinstance(datos["new_turn_player_id"], int)


@pytest.mark.asyncio
async def test_start_timer_called_twice_keeps_single_effective_task(db, monkeypatch):
    game, _ = _setup_game(db, 2)
    monkeypatch.setattr(crud, "TURN_TIMER_SECONDS", 2, raising=False)

    try:
        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            await crud._start_turn_timer(game.game_id, db)
            await asyncio.sleep(0.01)
            row1 = crud.TURN_TIMERS.get(game.game_id, {})
            task1 = row1.get("task")

            await crud._start_turn_timer(game.game_id, db)
            await asyncio.sleep(0.05)
            row2 = crud.TURN_TIMERS.get(game.game_id, {})
            task2 = row2.get("task")

            assert task2 is not None
            # Either reuses the same task or cancels the previous one and replaces it.
            assert task1 == task2 or task1.done()
    finally:
        await _cancel_all_timers()


@pytest.mark.asyncio
async def test_timer_emits_initial_update_minimal_structure(db, monkeypatch):
    game, players = _setup_game(db, 2)
    monkeypatch.setattr(crud, "TURN_TIMER_SECONDS", 2, raising=False)

    try:
        with patch("app.crud.manager.broadcast", new=AsyncMock()) as b:
            await crud._start_turn_timer(game.game_id, db)
            await asyncio.sleep(0.05)

            updates = [c for c in b.await_args_list if c.args[0].get("titulo") == "timer_update"]
            assert len(updates) >= 1
            datos = updates[0].args[0]["datos"]
            assert datos.get("game_id") == game.game_id
            assert datos.get("current_turn_player_id") == players[0].player_id
            assert isinstance(datos.get("remaining_seconds"), int)
    finally:
        await _cancel_all_timers()


@pytest.mark.asyncio
async def test_timer_task_can_be_cancelled_cleanly(db, monkeypatch):
    game, _ = _setup_game(db, 2)
    monkeypatch.setattr(crud, "TURN_TIMER_SECONDS", 3, raising=False)

    try:
        with patch("app.crud.manager.broadcast", new=AsyncMock()):
            await crud._start_turn_timer(game.game_id, db)
            await asyncio.sleep(0.02)

            row = crud.TURN_TIMERS.get(game.game_id, {})
            task = row.get("task")
            assert task is not None
            assert not task.done()

            task.cancel()
            await asyncio.sleep(0)
            assert task.cancelled() or task.done()
    finally:
        await _cancel_all_timers()