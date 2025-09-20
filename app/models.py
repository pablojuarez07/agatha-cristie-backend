from sqlalchemy import Column, Integer, String, ForeignKey, Boolean
from app.database import Base
from sqlalchemy.orm import relationship

class Player(Base):
    __tablename__ = "player"

    player_id = Column(Integer, primary_key=True, index=True)
    partida_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    birthday = Column(String(50), nullable=False)
    avatar = Column(String(50), nullable=True)
    murderer =  Column(Boolean, nullable=False)

class Card(Base):
    __tablename__ = "cards"

    card_id = Column(Integer, primary_key=True, index=True)
    partida_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True) 
    card_type = Column(String(50), nullable=False)
    description = Column(String(50), nullable=False)
    discarded =  Column(Boolean, nullable=False)

class Secret(Base):
    __tablename__ = "secrets"

    secret_id = Column(Integer, primary_key=True, index=True)
    partida_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True) 
    card_type = Column(String(50), nullable=False)
    description = Column(String(50), nullable=False)

class Game(Base):
    __tablename__ = "game"

    game_id = Column(Integer, primary_key=True, index=True)
    state = Column(String(50), nullable=False)
    max_players = Column(Integer, nullable=False)
    min_players = Column(Integer, nullable=False)
    host_id = Column(Integer, nullable=True)
