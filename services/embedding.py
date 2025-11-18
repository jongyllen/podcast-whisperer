import subprocess
import json
import os
import requests
import logging
from typing import List
from config import settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self):
        self.use_server_mode = settings.use_server_mode
        self.server_url = settings.llama_cpp_server_url or "http://localhost:8080"
        self.llama_cpp_path = settings.llama_cpp_path
        self.model_path = settings.embedding_model_path
        
        if not self.use_server_mode:
            # Try to find embedding binary (may not exist in all llama.cpp versions)
            if self.llama_cpp_path:
                self.embedding_binary = os.path.join(self.llama_cpp_path, "embedding")
            else:
                self.embedding_binary = None
    
    def generate_embedding_server(self, text: str) -> List[float]:
        """Generate embedding using llama.cpp server via HTTP"""
        try:
            # Try different endpoint formats based on llama.cpp server API
            endpoints_to_try = [
                ("/embedding", {"content": text}),
                ("/embedding", {"input": text}),
                ("/v1/embeddings", {"input": text, "model": "default"}),
            ]
            
            last_error = None
            for endpoint, payload in endpoints_to_try:
                try:
                    logger.info(f"Requesting embedding from {self.server_url}{endpoint}...")
                    response = requests.post(
                        f"{self.server_url}{endpoint}",
                        json=payload,
                        timeout=60  # Reduced from 120s - if it takes longer, something is wrong
                    )
                    response.raise_for_status()
                    data = response.json()
                    
                    # Handle different response formats
                    if isinstance(data, dict):
                        if "embedding" in data:
                            embedding = data["embedding"]
                            if isinstance(embedding, list) and len(embedding) > 0:
                                logger.info(f"Got embedding via {endpoint}, length: {len(embedding)}")
                                return embedding
                        elif "data" in data and len(data["data"]) > 0:
                            embedding = data["data"][0].get("embedding", [])
                            if isinstance(embedding, list) and len(embedding) > 0:
                                logger.info(f"Got embedding via {endpoint} (data format), length: {len(embedding)}")
                                return embedding
                        elif "embedding" in data and isinstance(data["embedding"], list):
                            logger.info(f"Got embedding via {endpoint}, length: {len(data['embedding'])}")
                            return data["embedding"]
                    elif isinstance(data, list) and len(data) > 0:
                        if isinstance(data[0], list):
                            # Nested list - flatten if needed
                            if isinstance(data[0][0], list):
                                # Double nested: [[[...]]] -> [...]
                                embedding = data[0][0]
                            else:
                                embedding = data[0]
                            logger.info(f"Got embedding via {endpoint} (list format), length: {len(embedding)}")
                            return embedding
                        elif isinstance(data[0], dict) and "embedding" in data[0]:
                            embedding = data[0]["embedding"]
                            # Handle nested embedding: [[...]] -> [...]
                            if isinstance(embedding, list) and len(embedding) > 0 and isinstance(embedding[0], list):
                                embedding = embedding[0]
                            logger.info(f"Got embedding via {endpoint} (list[dict] format), length: {len(embedding)}")
                            return embedding
                        else:
                            logger.info(f"Got embedding via {endpoint} (direct list), length: {len(data)}")
                            return data
                except requests.exceptions.RequestException as e:
                    last_error = e
                    logger.warning(f"Endpoint {endpoint} failed: {e}")
                    continue
            
            # If all endpoints failed, raise the last error
            raise RuntimeError(f"All embedding endpoints failed. Last error: {last_error}")
            
        except Exception as e:
            logger.error(f"Error generating embedding: {e}", exc_info=True)
            raise RuntimeError(f"Error calling llama.cpp server: {e}")
    
    def generate_embedding_binary(self, text: str) -> List[float]:
        """Generate embedding using llama.cpp binary directly"""
        if not self.model_path:
            raise ValueError(
                "EMBEDDING_MODEL_PATH is required for binary mode. "
                "Set it in .env or use server mode (USE_SERVER_MODE=true)."
            )
        
        if not self.embedding_binary or not os.path.exists(self.embedding_binary):
            raise FileNotFoundError(
                f"llama.cpp embedding binary not found at {self.embedding_binary}. "
                "Please set LLAMA_CPP_PATH in .env or use server mode (USE_SERVER_MODE=true)."
            )
        
        cmd = [
            self.embedding_binary,
            "-m", self.model_path,
            "-p", text
        ]
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=True
            )
            
            output = result.stdout.strip()
            
            # Try to parse JSON
            try:
                data = json.loads(output)
                if isinstance(data, dict) and "embedding" in data:
                    return data["embedding"]
                elif isinstance(data, list):
                    return data
            except json.JSONDecodeError:
                pass
            
            # Try parsing space-separated floats
            try:
                embedding = [float(x) for x in output.split()]
                if embedding:
                    return embedding
            except ValueError:
                pass
            
            raise ValueError(f"Could not parse embedding output: {output}")
            
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Error running llama.cpp embedding: {e.stderr}")
    
    def generate_embedding(self, text: str) -> List[float]:
        """
        Generate embedding for a single text using llama.cpp
        
        Args:
            text: Text to embed
            
        Returns:
            List of float values representing the embedding
        """
        if self.use_server_mode:
            return self.generate_embedding_server(text)
        else:
            return self.generate_embedding_binary(text)
    
    def generate_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts
        
        Args:
            texts: List of texts to embed
            
        Returns:
            List of embeddings
        """
        import time
        embeddings = []
        total = len(texts)
        start_time = time.time()
        
        for idx, text in enumerate(texts):
            chunk_start = time.time()
            embedding = self.generate_embedding(text)
            embeddings.append(embedding)
            chunk_time = time.time() - chunk_start
            
            if (idx + 1) % 5 == 0 or (idx + 1) == total:
                elapsed = time.time() - start_time
                avg_time = elapsed / (idx + 1)
                remaining = avg_time * (total - (idx + 1))
                logger.info(f"Embeddings: {idx + 1}/{total} ({chunk_time:.2f}s/chunk, ETA: {remaining:.0f}s)")
        
        total_time = time.time() - start_time
        logger.info(f"All embeddings generated in {total_time:.1f}s (avg: {total_time/total:.2f}s/chunk)")
        return embeddings


embedding_service = EmbeddingService()

