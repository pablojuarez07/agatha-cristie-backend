from fastapi import APIRouter
from .endpoints import websocket_router as ws_router

router = APIRouter()
router.include_router(ws_router)