from fastapi import APIRouter
from .rest.endpoints import router as endpoints_router

router = APIRouter()
router.include_router(endpoints_router)

# Puedes agregar más routers aquí si tienes diferentes versiones de API
# Por ejemplo: router.include_router(v2_router, prefix="/v2")