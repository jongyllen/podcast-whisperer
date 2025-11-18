from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import Optional
from pathlib import Path
import os
import logging
import requests

from database import get_db, Episode, Chunk, init_db, SessionLocal
from services.embedding import embedding_service
from services.completion import completion_service
from services.search import semantic_search
from config import settings
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    # Set CPU thread optimization
    os.environ['OMP_NUM_THREADS'] = str(settings.num_threads)
    os.environ['MKL_NUM_THREADS'] = str(settings.num_threads)
    os.environ['VECLIB_MAXIMUM_THREADS'] = str(settings.num_threads)
    os.environ['NUMEXPR_NUM_THREADS'] = str(settings.num_threads)
    logger.info(f"Set CPU threads to {settings.num_threads} for optimal performance")
    
    init_db()
    logger.info("Application started successfully")
    
    yield
    
    # Shutdown
    logger.info("Shutting down gracefully...")
    logger.info("Shutdown complete")


app = FastAPI(
    title="Podcast Whisperer",
    description="Local podcast transcription and Q&A system",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QuestionRequest(BaseModel):
    question: str
    episode_id: Optional[int] = None
    podcast_name: Optional[str] = None


class EpisodeResponse(BaseModel):
    id: int
    title: Optional[str]
    filename: str
    podcast_name: Optional[str] = None
    episode_number: Optional[int] = None
    tags: Optional[str] = None
    status: str
    created_at: str
    
    class Config:
        from_attributes = True


class AnswerResponse(BaseModel):
    answer: str
    reasoning: Optional[str] = None
    relevant_chunks: list[dict]


# ============================================================================
# API ENDPOINTS
# ============================================================================

@app.post("/ask", response_model=AnswerResponse)
async def ask_question(
    request: QuestionRequest,
    db: Session = Depends(get_db)
):
    """
    Ask a question about a podcast episode using semantic search and LLM completion
    """
    try:
        # Validate request
        if request.episode_id and request.podcast_name:
            raise HTTPException(status_code=400, detail="Cannot specify both episode_id and podcast_name")
        
        # Check if episode exists and is completed
        if request.episode_id:
            episode = db.query(Episode).filter(Episode.id == request.episode_id).first()
            if not episode:
                raise HTTPException(status_code=404, detail="Episode not found")
            if episode.status != "completed":
                raise HTTPException(
                    status_code=400, 
                    detail=f"Episode is still processing (status: {episode.status}). Please wait until it's completed."
                )
        elif request.podcast_name:
            # Check if podcast has any completed episodes
            count = db.query(Episode).filter(
                Episode.podcast_name == request.podcast_name,
                Episode.status == "completed"
            ).count()
            if count == 0:
                raise HTTPException(
                    status_code=404, 
                    detail=f"No completed episodes found for podcast '{request.podcast_name}'"
                )
        else:
            # No episode_id or podcast_name - search across all completed episodes
            count = db.query(Episode).filter(Episode.status == "completed").count()
            if count == 0:
                raise HTTPException(
                    status_code=404,
                    detail="No completed episodes found in the database"
                )
        
        # Generate embedding for the question
        query_embedding = embedding_service.generate_embedding(request.question)
        
        # Perform semantic search (only on completed episodes)
        # Use more results when searching across multiple episodes
        top_k = 5 if request.episode_id else 10
        results = semantic_search(
            db=db,
            query_embedding=query_embedding,
            episode_id=request.episode_id,
            podcast_name=request.podcast_name,
            top_k=top_k
        )
        
        if not results:
            return AnswerResponse(
                answer="I couldn't find any relevant information to answer your question.",
                relevant_chunks=[]
            )
        
        # Extract context chunks with episode metadata
        context_chunks_with_metadata = []
        relevant_chunks = []
        
        for chunk, similarity in results:
            # Get episode info for this chunk
            episode = db.query(Episode).filter(Episode.id == chunk.episode_id).first()
            episode_info = f"Episode: {episode.title or episode.filename}"
            if episode.episode_number:
                episode_info = f"Ep {episode.episode_number}: {episode.title or episode.filename}"
            
            # Add episode context to the chunk text
            context_chunks_with_metadata.append(f"[{episode_info}]\n{chunk.text}")
            
            # Format for response
            relevant_chunks.append({
                "text": chunk.text,
                "similarity": float(similarity),
                "start_time": chunk.start_time,
                "end_time": chunk.end_time,
                "episode_title": episode.title,
                "episode_number": episode.episode_number
            })
        
        # Generate answer using llama.cpp
        result = completion_service.complete(
            prompt=request.question,
            context_chunks=context_chunks_with_metadata
        )
        
        # If no reasoning was extracted, create a simple summary for UI display
        reasoning = result.get("reasoning")
        logger.info(f"Result from completion: {result}")
        logger.info(f"Reasoning extracted: {reasoning}")
        if not reasoning and relevant_chunks:
            reasoning = f"Found {len(relevant_chunks)} relevant segments from the podcast transcript. Using semantic search to match your question with the most relevant content."
            logger.info(f"Using fallback reasoning")
        
        response_dict = {
            "answer": result["answer"],
            "reasoning": reasoning,
            "relevant_chunks": relevant_chunks
        }
        logger.info(f"Returning response with keys: {response_dict.keys()}")
        return response_dict
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error answering question: {str(e)}")


@app.get("/episodes")
async def list_episodes(
    status: Optional[str] = None,
    podcast_name: Optional[str] = None,
    tag: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    List episodes with optional filtering
    """
    query = db.query(Episode)
    
    # Filter by status (default: only completed for search, all for admin)
    if status:
        query = query.filter(Episode.status == status)
    
    # Filter by podcast name
    if podcast_name:
        query = query.filter(Episode.podcast_name.ilike(f"%{podcast_name}%"))
    
    # Filter by tag
    if tag:
        query = query.filter(Episode.tags.ilike(f"%{tag}%"))
    
    episodes = query.order_by(Episode.created_at.desc()).all()
    result = []
    for ep in episodes:
        result.append(EpisodeResponse(
            id=ep.id,
            title=ep.title,
            filename=ep.filename,
            podcast_name=ep.podcast_name,
            episode_number=ep.episode_number,
            tags=ep.tags,
            status=ep.status,
            created_at=ep.created_at.isoformat()
        ))
    return result


@app.get("/episodes/filters")
async def get_filters(db: Session = Depends(get_db)):
    """
    Get available filter options
    """
    podcasts = db.query(Episode.podcast_name).distinct().filter(Episode.podcast_name.isnot(None)).all()
    all_tags = []
    for ep in db.query(Episode.tags).filter(Episode.tags.isnot(None)).all():
        if ep.tags:
            all_tags.extend([t.strip() for t in ep.tags.split(',')])
    
    return {
        "podcasts": [p[0] for p in podcasts if p[0]],
        "tags": sorted(set(all_tags))
    }


@app.get("/episodes/{episode_id}")
async def get_episode(episode_id: int, db: Session = Depends(get_db)):
    """
    Get details of a specific episode
    """
    episode = db.query(Episode).filter(Episode.id == episode_id).first()
    if not episode:
        raise HTTPException(status_code=404, detail="Episode not found")
    
    return EpisodeResponse(
        id=episode.id,
        title=episode.title,
        filename=episode.filename,
        podcast_name=episode.podcast_name,
        episode_number=episode.episode_number,
        tags=episode.tags,
        status=episode.status,
        created_at=episode.created_at.isoformat()
    )


@app.get("/health")
async def health_check():
    """Check health of all required services"""
    
    health_status = {
        "api": {"status": "healthy", "message": "API is running"},
        "database": {"status": "unknown", "message": "Checking..."},
        "llama_server": {"status": "unknown", "message": "Checking..."}
    }
    
    # Check database
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        health_status["database"] = {"status": "healthy", "message": "PostgreSQL connected"}
    except Exception as e:
        health_status["database"] = {"status": "unhealthy", "message": f"Database error: {str(e)}"}
    
    # Check llama-server
    try:
        llama_url = settings.llama_cpp_server_url or "http://localhost:8080"
        response = requests.get(f"{llama_url}/health", timeout=2)
        if response.status_code == 200:
            health_status["llama_server"] = {"status": "healthy", "message": f"Connected to {llama_url}"}
        else:
            health_status["llama_server"] = {"status": "unhealthy", "message": f"Server returned {response.status_code}"}
    except requests.exceptions.ConnectionError:
        health_status["llama_server"] = {"status": "unhealthy", "message": "Cannot connect to llama-server. Is it running on port 8080?"}
    except Exception as e:
        health_status["llama_server"] = {"status": "unhealthy", "message": f"Error: {str(e)}"}
    
    # Overall status
    all_healthy = all(service["status"] == "healthy" for service in health_status.values())
    
    return {
        "overall": "healthy" if all_healthy else "degraded",
        "services": health_status
    }


# Mount Astro frontend (must be last to not interfere with API routes)
dist_dir = Path("frontend/dist")
if dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

