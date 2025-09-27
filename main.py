from fastapi import FastAPI,Depends
from app.api.rest.routes import router as rest_router
from app.api.websocket.router import router as ws_router
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="API Juego de Cartas", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Incluir las rutas de la API
app.include_router(rest_router)
app.include_router(ws_router)

@app.get("/")
async def root():
    return {"message": "API Juego de Cartas - Bienvenido"}


#db_dependency = Annotated[Session, Depends(get_db)]