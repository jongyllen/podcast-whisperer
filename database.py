from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, DateTime, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from pgvector.sqlalchemy import Vector
from datetime import datetime
from config import settings

engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Episode(Base):
    __tablename__ = "episodes"
    
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=True)
    filename = Column(String, nullable=False)
    podcast_name = Column(String, nullable=True)
    episode_number = Column(Integer, nullable=True)
    tags = Column(Text, nullable=True)  # JSON array or comma-separated
    transcript = Column(Text, nullable=True)
    status = Column(String, default="processing")  # processing, completed, failed
    created_at = Column(DateTime, default=datetime.utcnow)
    
    chunks = relationship("Chunk", back_populates="episode", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunks"
    
    id = Column(Integer, primary_key=True, index=True)
    episode_id = Column(Integer, ForeignKey("episodes.id"), nullable=False)
    text = Column(Text, nullable=False)
    start_time = Column(Integer, nullable=True)  # Start time in seconds
    end_time = Column(Integer, nullable=True)    # End time in seconds
    embedding = Column(Vector(settings.embedding_dimension), nullable=True)
    
    episode = relationship("Episode", back_populates="chunks")


class JobLog(Base):
    __tablename__ = "job_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    episode_id = Column(Integer, ForeignKey("episodes.id"), nullable=False)
    level = Column(String, nullable=False)  # INFO, WARNING, ERROR
    message = Column(Text, nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow)
    
    episode = relationship("Episode")


def init_db():
    """Initialize database and create tables"""
    # Enable pgvector extension first
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    
    # Create tables
    Base.metadata.create_all(bind=engine)
    
    # Migrations
    with engine.connect() as conn:
        try:
            # Episode columns (older migrations)
            conn.execute(text("ALTER TABLE episodes ADD COLUMN IF NOT EXISTS podcast_name VARCHAR"))
            conn.execute(text("ALTER TABLE episodes ADD COLUMN IF NOT EXISTS episode_number INTEGER"))
            conn.execute(text("ALTER TABLE episodes ADD COLUMN IF NOT EXISTS tags TEXT"))
            
            # Chunk columns migration (rename content -> text, add timestamps)
            conn.execute(text("ALTER TABLE chunks RENAME COLUMN content TO text"))
            conn.execute(text("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS start_time INTEGER"))
            conn.execute(text("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS end_time INTEGER"))
            conn.execute(text("ALTER TABLE chunks DROP COLUMN IF EXISTS chunk_index"))
            
            # Create transcription stats table for tracking performance
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS transcription_stats (
                    id SERIAL PRIMARY KEY,
                    audio_duration FLOAT NOT NULL,
                    transcription_time FLOAT NOT NULL,
                    segment_count INTEGER NOT NULL,
                    char_count INTEGER NOT NULL,
                    realtime_factor FLOAT NOT NULL,
                    chars_per_second FLOAT NOT NULL,
                    model_name VARCHAR NOT NULL,
                    num_threads INTEGER NOT NULL,
                    device_type VARCHAR NOT NULL,
                    compute_type VARCHAR,
                    gpu_name TEXT,
                    platform VARCHAR NOT NULL,
                    processor TEXT,
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """))
            
            # Add new GPU columns if table already exists
            conn.execute(text("ALTER TABLE transcription_stats ADD COLUMN IF NOT EXISTS compute_type VARCHAR"))
            conn.execute(text("ALTER TABLE transcription_stats ADD COLUMN IF NOT EXISTS gpu_name TEXT"))
            
            # Create index for faster queries (include compute_type for GPU/CPU distinction)
            conn.execute(text("""
                CREATE INDEX IF NOT EXISTS idx_transcription_stats_lookup 
                ON transcription_stats(model_name, device_type, compute_type, created_at DESC)
            """))
            
            conn.commit()
        except Exception:
            # Migrations might already be applied or table doesn't exist yet
            conn.rollback()


def get_db():
    """Dependency for getting database session"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
