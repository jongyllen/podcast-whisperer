from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Tuple
from database import Chunk, Episode


def semantic_search(
    db: Session,
    query_embedding: List[float],
    episode_id: int = None,
    podcast_name: str = None,
    top_k: int = 5
) -> List[Tuple[Chunk, float]]:
    """
    Perform semantic search using pgvector
    
    Args:
        db: Database session
        query_embedding: Embedding vector for the query
        episode_id: Optional episode ID to filter by specific episode
        podcast_name: Optional podcast name to filter by all episodes of a podcast
        top_k: Number of results to return
        
    Returns:
        List of tuples (Chunk, similarity_score)
    """
    # Convert embedding to string format for pgvector
    # Ensure all values are valid floats (filter out NaN, inf, etc.)
    import math
    valid_embedding = [
        float(x) if not (math.isnan(x) or math.isinf(x)) else 0.0 
        for x in query_embedding
    ]
    embedding_str = "[" + ",".join(map(str, valid_embedding)) + "]"
    
    # Build query - only search completed episodes
    if episode_id:
        # Search within a specific episode
        query_sql = f"""
            SELECT c.id, c.episode_id, c.text, c.start_time, c.end_time,
                   1 - (c.embedding <=> '{embedding_str}'::vector) as similarity
            FROM chunks c
            JOIN episodes e ON c.episode_id = e.id
            WHERE c.episode_id = :episode_id 
              AND c.embedding IS NOT NULL
              AND e.status = 'completed'
            ORDER BY c.embedding <=> '{embedding_str}'::vector
            LIMIT :top_k
        """
        result = db.execute(
            text(query_sql),
            {
                "episode_id": episode_id,
                "top_k": top_k
            }
        )
    elif podcast_name:
        # Search across all episodes of a specific podcast
        query_sql = f"""
            SELECT c.id, c.episode_id, c.text, c.start_time, c.end_time,
                   1 - (c.embedding <=> '{embedding_str}'::vector) as similarity
            FROM chunks c
            JOIN episodes e ON c.episode_id = e.id
            WHERE e.podcast_name = :podcast_name
              AND c.embedding IS NOT NULL
              AND e.status = 'completed'
            ORDER BY c.embedding <=> '{embedding_str}'::vector
            LIMIT :top_k
        """
        result = db.execute(
            text(query_sql),
            {
                "podcast_name": podcast_name,
                "top_k": top_k
            }
        )
    else:
        # Search across all completed episodes
        query_sql = f"""
            SELECT c.id, c.episode_id, c.text, c.start_time, c.end_time,
                   1 - (c.embedding <=> '{embedding_str}'::vector) as similarity
            FROM chunks c
            JOIN episodes e ON c.episode_id = e.id
            WHERE c.embedding IS NOT NULL
              AND e.status = 'completed'
            ORDER BY c.embedding <=> '{embedding_str}'::vector
            LIMIT :top_k
        """
        result = db.execute(
            text(query_sql),
            {
                "top_k": top_k
            }
        )
    
    # Fetch chunks with similarity scores
    results = []
    for row in result:
        chunk = db.query(Chunk).filter(Chunk.id == row.id).first()
        if chunk:
            results.append((chunk, float(row.similarity)))
    
    return results

