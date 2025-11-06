import asyncio
from fastapi import HTTPException
from inspect import signature, iscoroutinefunction
from app.api.websocket.manager import manager

def _broadcast_error(status_code: int, detail: str, game_id: int | None = None):
    """Emite un WS 'mensaje_error'. Si hay game_id lo dirige al room, si no es global.
    Intenta usar el loop actual; si no hay, ejecuta puntualmente con asyncio.run()."""
    payload = {
        "titulo": "mensaje_error",
        "datos": {
            "detail": str(detail),
        },
    }
    if game_id is not None:
        payload["datos"]["game_id"] = int(game_id)
    try:
        loop = asyncio.get_running_loop()
        # Si hay loop, disparar tarea no bloqueante
        if game_id is not None:
            loop.create_task(manager.broadcast(payload, str(game_id)))
        else:
            loop.create_task(manager.broadcast(payload))
    except RuntimeError:
        # No hay loop en este hilo: ejecutar de forma aislada
        try:
            if game_id is not None:
                asyncio.run(manager.broadcast(payload, str(game_id)))
            else:
                asyncio.run(manager.broadcast(payload))
        except Exception:
            pass
    except Exception:
        # Nunca bloquear por fallo de broadcast
        pass

def _extract_game_id_from_call(func, args, kwargs) -> int | None:
    """Intenta inferir game_id mirando kwargs y orden de parámetros."""
    if "game_id" in kwargs and isinstance(kwargs["game_id"], int):
        return kwargs["game_id"]
    # Revisar firma para mapear args posicionales
    try:
        params = list(signature(func).parameters.items())
        for idx, (name, _) in enumerate(params):
            if name == "game_id" and idx < len(args) and isinstance(args[idx], int):
                return args[idx]
    except Exception:
        pass
    return None

def ws_error_handler(func):
    """Decorador que garantiza broadcast 'mensaje_error' ante cualquier HTTPException u error inesperado."""
    if iscoroutinefunction(func):
        async def _async_wrapper(*args, **kwargs):
            game_id = _extract_game_id_from_call(func, args, kwargs)
            try:
                return await func(*args, **kwargs)
            except HTTPException as he:
                if not getattr(he, "_ws_broadcasted", False):
                    _broadcast_error(he.status_code, he.detail, game_id)
                    try:
                        setattr(he, "_ws_broadcasted", True)
                    except Exception:
                        pass
                raise
            except asyncio.CancelledError:
                # Cancelado explícitamente: no es error de negocio
                raise
            except Exception as e:
                detail = f"Error interno: {e}"
                if not getattr(e, "_ws_broadcasted", False):
                    _broadcast_error(500, detail, game_id)
                    try:
                        setattr(e, "_ws_broadcasted", True)
                    except Exception:
                        pass
                # Re-lanzar excepción original para no alterar flujos internos
                raise
        return _async_wrapper
    else:
        def _sync_wrapper(*args, **kwargs):
            game_id = _extract_game_id_from_call(func, args, kwargs)
            try:
                return func(*args, **kwargs)
            except HTTPException as he:
                if not getattr(he, "_ws_broadcasted", False):
                    _broadcast_error(he.status_code, he.detail, game_id)
                    try:
                        setattr(he, "_ws_broadcasted", True)
                    except Exception:
                        pass
                raise
            except asyncio.CancelledError:
                raise
            except Exception as e:
                detail = f"Error interno: {e}"
                if not getattr(e, "_ws_broadcasted", False):
                    _broadcast_error(500, detail, game_id)
                    try:
                        setattr(e, "_ws_broadcasted", True)
                    except Exception:
                        pass
                raise
        return _sync_wrapper


