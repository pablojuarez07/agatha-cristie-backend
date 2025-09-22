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
    
    game = relationship("Game", back_populates="players")
    cards = relationship("Card", back_populates="player")
    secrets = relationship("Secret", back_populates="player")

class Card(Base):
    __tablename__ = "cards"

    card_id = Column(Integer, primary_key=True, index=True)
    partida_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True) 
    card_type = Column(String(50), nullable=False)
    description = Column(String(50), nullable=False)
    discarded =  Column(Boolean, nullable=False)
    
    player = relationship("Player", back_populates="cards")
    game = relationship("Game", back_populates="cards")

class Secret(Base):
    __tablename__ = "secrets"

    secret_id = Column(Integer, primary_key=True, index=True)
    partida_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True) 
    card_type = Column(String(50), nullable=False)
    description = Column(String(50), nullable=False)
    
    player = relationship("Player", back_populates="secrets")
    game = relationship("Game", back_populates="secrets")

class Game(Base):
    __tablename__ = "game"

    game_id = Column(Integer, primary_key=True, index=True)
    state = Column(String(50), nullable=False)
    max_players = Column(Integer, nullable=False)
    min_players = Column(Integer, nullable=False)
    host_id = Column(Integer, nullable=True)
    
    players = relationship("Player", back_populates="game")
    cards = relationship("Card", back_populates="game")
    secrets = relationship("Secret", back_populates="game")
    host = relationship("Player", foreign_keys=[host_id])
