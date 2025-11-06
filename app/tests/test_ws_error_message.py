import asyncio
import pytest
from fastapi import HTTPException
from unittest.mock import AsyncMock, patch

from app.game import ws_error_manager as wem

@pytest.mark.asyncio
async def test_async_http_exception_broadcasts_error_with_game_id():
    @wem.ws_error_handler
    async def failing(game_id: int):
        raise HTTPException(status_code=422, detail="Dato inválido")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            await failing(77)
        await asyncio.sleep(0)  # dejar correr create_task
        assert b.await_count == 1
        payload, room = b.await_args_list[0].args
        assert room == "77"
        assert payload["titulo"] == "mensaje_error"
        assert payload["datos"]["status_code"] == 422
        assert payload["datos"]["detail"] == "Dato inválido"
        assert payload["datos"]["game_id"] == 77


def test_sync_http_exception_broadcasts_global():
    @wem.ws_error_handler
    def failing_sync():
        raise HTTPException(status_code=404, detail="No encontrado")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            failing_sync()
        # En sync, _broadcast_error usa asyncio.run → la llamada se ejecuta directamente
        assert b.await_count == 1
        args = b.await_args_list[0].args
        # Global: solo payload
        assert len(args) == 1
        payload = args[0]
        assert payload["titulo"] == "mensaje_error"
        assert payload["datos"]["status_code"] == 404
        assert payload["datos"]["detail"] == "No encontrado"
        assert "game_id" not in payload["datos"]


@pytest.mark.asyncio
async def test_async_generic_exception_broadcasts_500():
    @wem.ws_error_handler
    async def boom(game_id: int):
        raise RuntimeError("fallo interno X")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(RuntimeError):
            await boom(5)
        await asyncio.sleep(0)
        payload, room = b.await_args_list[0].args
        assert room == "5"
        assert payload["datos"]["status_code"] == 500
        assert "fallo interno X" in payload["datos"]["detail"]


@pytest.mark.asyncio
async def test_cancelled_error_no_broadcast():
    @wem.ws_error_handler
    async def cancelled(game_id: int):
        raise asyncio.CancelledError()

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(asyncio.CancelledError):
            await cancelled(9)
        await asyncio.sleep(0)
        assert b.await_count == 0

@pytest.mark.asyncio
async def test_no_double_broadcast_same_http_exception_instance():
    exc = HTTPException(status_code=400, detail="duplicado")

    @wem.ws_error_handler
    async def fail_once(game_id: int):
        raise exc

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        for _ in range(2):
            with pytest.raises(HTTPException):
                await fail_once(11)
            await asyncio.sleep(0)
        # Solo 1 broadcast porque el mismo objeto ya marcado
        assert b.await_count == 1
        payload, room = b.await_args_list[0].args
        assert room == "11"
        assert payload["datos"]["status_code"] == 400


@pytest.mark.asyncio
async def test_game_id_inferred_from_positional():
    @wem.ws_error_handler
    async def pos_fun(game_id, other):
        raise HTTPException(status_code=418, detail="teapot")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            await pos_fun(42, "x")
        await asyncio.sleep(0)
        payload, room = b.await_args_list[0].args
        assert room == "42"
        assert payload["datos"]["status_code"] == 418
        assert payload["datos"]["detail"] == "teapot"


import sys

@pytest.mark.asyncio
async def test_async_http_exception_without_game_id_broadcasts_global():
    @wem.ws_error_handler
    async def failing_no_gid():
        raise HTTPException(status_code=409, detail="conflicto")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            await failing_no_gid()
        await asyncio.sleep(0)
        # Aceptar ambas firmas: (payload) o (payload, None)
        args = b.await_args_list[0].args
        assert len(args) in (1, 2)
        payload = args[0]
        assert payload["titulo"] == "mensaje_error"
        assert payload["datos"]["status_code"] == 409
        assert payload["datos"]["detail"] == "conflicto"
        if len(args) == 2:
            assert args[1] is None


def test_sync_generic_exception_broadcasts_500_global():
    @wem.ws_error_handler
    def boom_sync():
        raise ValueError("x explotó")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(ValueError):
            boom_sync()
        args = b.await_args_list[0].args
        payload = args[0]
        assert payload["titulo"] == "mensaje_error"
        assert payload["datos"]["status_code"] == 500
        assert "x explotó" in payload["datos"]["detail"]


@pytest.mark.asyncio
async def test_kwargs_game_id_inference_works():
    @wem.ws_error_handler
    async def failing_kw_only(*, game_id: int):
        raise HTTPException(status_code=401, detail="auth")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            await failing_kw_only(game_id=1234)
        await asyncio.sleep(0)
        payload, room = b.await_args_list[0].args
        assert room == "1234"
        assert payload["datos"]["status_code"] == 401
        assert payload["datos"]["detail"] == "auth"


@pytest.mark.asyncio
async def test_positional_game_id_not_first_param_extracted():
    @wem.ws_error_handler
    async def fn(other, game_id: int, tail=None):
        raise HTTPException(status_code=410, detail="gone")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            await fn("x", 55, tail="y")
        await asyncio.sleep(0)
        payload, room = b.await_args_list[0].args
        assert room == "55"
        assert payload["datos"]["status_code"] == 410


def test_decorator_passthrough_return_value_sync():
    @wem.ws_error_handler
    def ok_sync(game_id: int):
        return {"ok": True, "game_id": game_id}

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        res = ok_sync(9)
        assert res == {"ok": True, "game_id": 9}
        b.assert_not_called()


@pytest.mark.asyncio
async def test_decorator_passthrough_return_value_async():
    @wem.ws_error_handler
    async def ok_async(game_id: int):
        return "done"

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        res = await ok_async(1)
        assert res == "done"
        b.assert_not_called()


@pytest.mark.asyncio
async def test_broadcast_failure_is_ignored_and_original_exception_is_raised():
    @wem.ws_error_handler
    async def failing(game_id: int):
        raise HTTPException(status_code=400, detail="bad")

    async def raise_on_broadcast(*args, **kwargs):
        raise RuntimeError("broadcast falló")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock(side_effect=raise_on_broadcast)) as b:
        # Debe relanzar la HTTPException original, no la del broadcast
        with pytest.raises(HTTPException) as ei:
            await failing(7)
        assert ei.value.status_code == 400
        # La excepción del broadcast no debe propagarse
        await asyncio.sleep(0)
        assert b.await_count >= 1


@pytest.mark.asyncio
async def test_double_wrapped_no_double_broadcast():
    @wem.ws_error_handler
    @wem.ws_error_handler
    async def failing(game_id: int):
        raise HTTPException(status_code=400, detail="envuelto 2 veces")

    with patch("app.game.ws_error_manager.manager.broadcast", new=AsyncMock()) as b:
        with pytest.raises(HTTPException):
            await failing(3)
        await asyncio.sleep(0)
        # Algunos decoradores idempotentes marcan la excepción para evitar duplicados
        assert b.await_count == 1