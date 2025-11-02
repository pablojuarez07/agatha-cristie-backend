from sqlalchemy import Column, Integer, String, ForeignKey, Boolean, Date
from app.database import Base
from sqlalchemy.orm import relationship

class Player(Base):
    __tablename__ = "player"

    player_id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    name = Column(String(50), nullable=False)
    birthday = Column(Date, nullable=False)
    avatar = Column(String(50), nullable=True)
    murderer =  Column(Boolean, nullable=False)
    accomplice =  Column(Boolean, nullable=False)
    social_disgrace = Column(Boolean, nullable=False, default=False)
    
    game = relationship("Game", back_populates="players", foreign_keys=[game_id])
    cards = relationship("Card", back_populates="player")
    secrets = relationship("Secret", back_populates="player")
    detective_sets = relationship("Sets", back_populates="player")

class Card(Base):
    __tablename__ = "cards"

    card_id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True) 
    card_type = Column(String(50), nullable=False)
    description = Column(String(50), nullable=False)
    discarded =  Column(Boolean, nullable=False)
    
    player = relationship("Player", back_populates="cards")
    game = relationship("Game", back_populates="cards", foreign_keys=[game_id])
    deck_entry = relationship("Deck", back_populates="card", uselist=False)

class Secret(Base):
    __tablename__ = "secrets"

    secret_id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True) 
    card_type = Column(String(50), nullable=False)
    description = Column(String(50), nullable=False)
    revealed =  Column(Boolean, nullable=False, default=False)
    
    player = relationship("Player", back_populates="secrets")
    game = relationship("Game", back_populates="secrets", foreign_keys=[game_id])
    
class Deck(Base):
    __tablename__ = "deck"

    deck_id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    card_id = Column(Integer, ForeignKey("cards.card_id"), nullable=False)
    position_regular = Column(Integer, nullable=True)
    position_discard = Column(Integer, nullable=True)
    position_draft = Column(Integer, nullable=True)
    discarded =  Column(Boolean, nullable=False, default=False)
    taken =  Column(Boolean, nullable=False, default=False)
    draft = Column(Boolean, nullable=False, default=False)
    
    game = relationship("Game", back_populates="deck", foreign_keys=[game_id])
    card = relationship("Card", back_populates="deck_entry", foreign_keys=[card_id])

class Game(Base):
    __tablename__ = "game"

    game_id = Column(Integer, primary_key=True, index=True)
    state = Column(String(50), nullable=False)
    max_players = Column(Integer, nullable=False)
    min_players = Column(Integer, nullable=False)
    host_id = Column(Integer, ForeignKey("player.player_id"), nullable=True)
    turn_player_id = Column(Integer, ForeignKey("player.player_id"), nullable=True)
    event_active = Column(String(100), nullable=True)
    
    players = relationship("Player", back_populates="game", foreign_keys=[Player.game_id])
    cards = relationship("Card", back_populates="game", foreign_keys=[Card.game_id])
    secrets = relationship("Secret", back_populates="game", foreign_keys=[Secret.game_id])
    host = relationship("Player", foreign_keys=[host_id])
    deck = relationship("Deck", back_populates="game", cascade="all, delete-orphan")
    detective_sets = relationship("Sets", back_populates="game", cascade="all, delete-orphan")

class Turn(Base):
    __tablename__ = "turn"

    turn_id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=False)
    turn_number = Column(Integer, nullable=False)
    
    game = relationship("Game", foreign_keys=[game_id])
    player = relationship("Player", foreign_keys=[player_id])

class Sets(Base):
    __tablename__ = "detective_sets"
    
    set_id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game.game_id"), nullable=False)
    player_id = Column(Integer, ForeignKey("player.player_id"), nullable=False)
    detective_type = Column(String(50), nullable=False)  # hercule_poirot, miss_marple, etc, cambiar a descripcion?
    status = Column(String(20), nullable=False, default="incomplete")  # incomplete, complete, played
    cards_required = Column(Integer, nullable=False)  # Cantidad necesaria para completar el set
    
    game = relationship("Game", back_populates="detective_sets")
    player = relationship("Player", back_populates="detective_sets")
    set_cards = relationship("SetCards", back_populates="detective_set")

class SetCards(Base):
    __tablename__ = "detective_set_cards"
    
    set_card_id = Column(Integer, primary_key=True, index=True)
    set_id = Column(Integer, ForeignKey("detective_sets.set_id"), nullable=False)
    card_id = Column(Integer, ForeignKey("cards.card_id"), nullable=False)
    
    detective_set = relationship("Sets", back_populates="set_cards")
    card = relationship("Card")