from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker 


DATABASE_URL = "mysql+pymysql://root:root@localhost:3306/application_is"
"Cambiar nombre y contraseña de sql por el tuyo"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

