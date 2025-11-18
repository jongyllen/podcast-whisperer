from typing import List, Dict


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 200) -> List[Dict[str, any]]:
    """
    Split text into overlapping chunks
    
    Args:
        text: The text to chunk
        chunk_size: Target size of each chunk (in characters)
        overlap: Number of characters to overlap between chunks
        
    Returns:
        List of dicts with 'text', 'start', and 'end' keys
    """
    if not text:
        return []
    
    chunks = []
    start = 0
    text_length = len(text)
    chunk_index = 0
    
    while start < text_length:
        end = start + chunk_size
        
        # If this isn't the last chunk, try to break at a sentence boundary
        if end < text_length:
            # Look for sentence endings near the chunk boundary
            for punct in ['. ', '.\n', '! ', '!\n', '? ', '?\n']:
                last_punct = text.rfind(punct, start, end)
                if last_punct != -1:
                    end = last_punct + 1
                    break
        
        chunk = text[start:end].strip()
        if chunk:
            chunks.append({
                'text': chunk,
                'start': chunk_index,  # Sequential index (no timestamps available for plain text)
                'end': chunk_index + 1
            })
            chunk_index += 1
        
        # Move start position forward, accounting for overlap
        start = end - overlap
    
    return chunks

