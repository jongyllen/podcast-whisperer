from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    database_url: str
    llama_cpp_path: Optional[str] = None  # Only needed for binary mode
    llama_cpp_server_url: Optional[str] = None  # e.g., "http://localhost:8080"
    embedding_model_path: Optional[str] = None  # Only needed for binary mode
    completion_model_path: Optional[str] = None  # Only needed for binary mode
    whisper_model: str = "base"
    whisper_device: str = "cpu"  # "cpu" or "cuda" for GPU acceleration
    whisper_compute_type: str = "int8"  # int8 (CPU), float16 (GPU), float32
    use_server_mode: bool = True  # Use HTTP server mode instead of binary
    embedding_dimension: int = 4096  # Dimension of embeddings (model-dependent)
    num_threads: int = 8  # Number of threads for processing
    chunk_size: int = 500  # Target size for text chunks (characters)
    chunk_overlap: int = 50  # Overlap between chunks (characters)
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()

