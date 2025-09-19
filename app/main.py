from typing import Annotated
from fastapi import FastAPI,Depends
from api.routes import router as api_router
from app.database import SessionLocal, engine
from sqlalchemy.orm import Session
from app import models


app = FastAPI(title="API Juego de Cartas", version="1.0")


# Incluir las rutas de la API
app.include_router(api_router)

@app.get("/")
async def root():
    return {"message": "API Juego de Cartas - Bienvenido"}


#db_dependency = Annotated[Session, Depends(get_db)]