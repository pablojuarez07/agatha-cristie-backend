import pytest
from app.models import Base, Card
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DATABASE_URL = "sqlite:///:memory:"


test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,  
    pool_pre_ping=True,
    pool_recycle=-1,
    echo=False  
)

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

Base.metadata.create_all(bind=test_engine)

@pytest.fixture
def db_session(request):
    """Fixture que proporciona una sesión de test limpia"""
    session = TestingSessionLocal()
    
    try:
        # Si el test pasó una factory de cartas, la usamos
        if hasattr(request, "param") and request.param is not None:
            factory_fn = request.param
            cards = factory_fn() if callable(factory_fn) else factory_fn
            session.add_all(cards)
            session.commit()
        
        yield session
        
    finally:
        # Limpiar 
        session.rollback()  # Por si quedó alguna transacción pendiente
        
        # Borrar 
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()
        session.close()


def get_test_db():
    """
    Función para override que usa la MISMA engine de testing
    Esta función reemplaza get_db() durante los tests
    """
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
