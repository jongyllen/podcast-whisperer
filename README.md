# 🎙️ Podcast Whisperer

A local-first podcast transcription and Q&A system powered by AI. Process your podcast audio files locally with Whisper for transcription, store embeddings in PostgreSQL with pgvector, and chat with your podcasts using llama.cpp.

## Features

- **Local Processing**: All transcription and embedding generation happens on your machine
- **Semantic Search**: Find relevant podcast segments using vector similarity search
- **Smart Q&A**: Ask questions about your podcasts and get contextual answers
- **Privacy-First**: No data leaves your machine - everything runs locally
- **Modern UI**: Clean, responsive interface inspired by llama.cpp

## Architecture

```
┌──────────────────┐
│   CLI Tool       │  ← Process audio files (transcription + embeddings)
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│   PostgreSQL     │  ← Store transcripts, chunks, and embeddings
│   + pgvector     │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│   Web App        │  ← Browse episodes and chat with your podcasts
│  (FastAPI+Astro) │
└──────────────────┘
         │
         ▼
┌──────────────────┐
│  llama.cpp       │  ← Generate embeddings and completions
│    server        │
└──────────────────┘
```

## Setup

### 1. Prerequisites

- Python 3.10+
- PostgreSQL with pgvector extension
- Node.js 18+ (for frontend)
- llama.cpp server running locally

### 2. Install Dependencies

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install Python packages
pip install -r requirements.txt

# Install frontend dependencies
cd frontend
npm install
cd ..
```

### 3. Database Setup

```bash
# Create database
createdb podcast_whisperer

# Enable pgvector extension
psql podcast_whisperer -c "CREATE EXTENSION vector;"
```

### 4. Configuration

Create a `.env` file in the project root:

```env
# Database
DATABASE_URL=postgresql://localhost/podcast_whisperer

# llama.cpp server
LLAMA_CPP_SERVER_URL=http://localhost:8080

# Whisper model (choices: tiny, base, small, medium, large-v3)
WHISPER_MODEL=large-v3

# Embedding dimension (must match your llama.cpp model)
EMBEDDING_DIMENSION=2880

# Chunk settings
CHUNK_SIZE=500
CHUNK_OVERLAP=50

# Performance
NUM_THREADS=8
```

### 5. Start llama.cpp Server

Download a model and start the llama-server:

```bash
# Example with a reasoning model
llama-server -m models/gpt-oss-20b-Q4_K_M.gguf \
  --port 8080 \
  --embedding \
  --ctx-size 8192 \
  -ngl 0
```

**Important**: Your model must support embeddings (`--embedding` flag) and the embedding dimension must match your `.env` configuration.

## Usage

### Processing Audio Files

Use the CLI tool to process podcast audio files:

```bash
# Process a single file
python cli.py process audio.mp3

# Process with metadata
python cli.py process audio.mp3 \
  --podcast "My Podcast" \
  --title "Episode 1: Introduction" \
  --episode 1

# Process multiple files
python cli.py process *.mp3 --skip-existing

# Process entire directory
python cli.py batch /path/to/podcasts/ --podcast "My Podcast"

# List all processed episodes
python cli.py list
```

**Processing Steps:**
1. 🎤 **Transcription**: Converts audio to text using faster-whisper
2. ✂️ **Chunking**: Splits transcript into overlapping chunks
3. 🧠 **Embedding**: Generates vector embeddings for each chunk
4. 💾 **Storage**: Saves everything to PostgreSQL

**Filename Convention:**
The CLI attempts to auto-detect metadata from filenames like:
```
podcastname_episodetitle_YYYYMMDD_*.mp3
```

### Running the Web App

```bash
# Build frontend
cd frontend
npm run build
cd ..

# Start the web server
source venv/bin/activate
python -m uvicorn main:app --reload
```

Open [http://localhost:8000](http://localhost:8000) in your browser.

### Using the Chat Interface

1. **Select a Podcast**: Use the dropdown to filter episodes by podcast
2. **Select an Episode**: Click an episode from the sidebar
3. **Choose Search Scope**:
   - "Just this episode" - Search only the selected episode
   - "All episodes of this podcast" - Search across all episodes of that podcast
4. **Ask Questions**: Type your question and get AI-powered answers with reasoning

## Examples

### Processing Examples

```bash
# Process a podcast series
python cli.py batch ~/podcasts/my-show/ \
  --podcast "My Show" \
  --skip-existing

# Re-process a failed episode (will use existing transcript if available)
python cli.py process episode_failed.mp3

# Process with specific metadata
python cli.py process interview.mp3 \
  --podcast "Interviews" \
  --title "Interview with Jane Doe" \
  --episode 42 \
  --tags "technology,AI,future"

# List all episodes
python cli.py list

# Update episode metadata
python cli.py update 123 --podcast "New Podcast Name" --title "New Title"
python cli.py update 123 --episode 42 --tags "tech,ai"

# Delete an episode and all its data (transcript, embeddings, stats)
python cli.py delete 123              # Interactive (asks for confirmation)
python cli.py delete 123 --force      # Skip confirmation
```

### Chat Examples

**Question**: "Summera avsnittet"  
**Answer**: Full episode summary in Swedish

**Question**: "What did they say about AI safety?"  
**Answer**: Contextual answer with relevant quotes

**Reasoning Block**: See the AI's thought process (collapsed by default)

## Development

### Project Structure

```
podcast-whisperer/
├── cli.py                 # CLI tool for processing
├── main.py                # FastAPI web server
├── database.py            # Database models and session
├── config.py              # Configuration management
├── services/
│   ├── transcription.py   # Whisper transcription
│   ├── chunking.py        # Text chunking
│   ├── embedding.py       # Embedding generation
│   ├── completion.py      # LLM completion
│   └── search.py          # Semantic search
├── frontend/              # Astro frontend
│   ├── src/
│   │   ├── components/    # UI components
│   │   ├── scripts/       # TypeScript logic
│   │   └── styles/        # Global styles
│   └── dist/              # Built static files
└── requirements.txt       # Python dependencies
```

### Running Development Server

```bash
# Terminal 1: llama-server
llama-server -m models/your-model.gguf --embedding --port 8080

# Terminal 2: FastAPI (with hot reload)
source venv/bin/activate
python -m uvicorn main:app --reload

# Terminal 3: Frontend development (optional)
cd frontend
npm run dev
```

## Troubleshooting

### Embedding Dimension Mismatch

If you see errors about embedding dimensions:

1. Check your model's embedding dimension:
   ```bash
   curl http://localhost:8080/embedding -d '{"content":"test"}' | jq '.embedding | length'
   ```

2. Update `.env`:
   ```env
   EMBEDDING_DIMENSION=2880  # or whatever your model outputs
   ```

3. Drop and recreate the chunks table:
   ```sql
   DROP TABLE chunks;
   # Restart the app to recreate with new dimension
   ```

### Slow Processing

- **Transcription**: Use a smaller Whisper model (`medium` or `small` instead of `large-v3`)
- **Embeddings**: Ensure llama-server is using GPU (`-ngl 99` for full offload)
- **CPU**: Adjust `NUM_THREADS` in `.env` to match your CPU cores

### llama-server Not Responding

```bash
# Check if running
curl http://localhost:8080/health

# Check logs for errors
# Restart with more verbose logging
llama-server -m model.gguf --embedding --port 8080 --log-format text
```

### Database Connection Issues

```bash
# Verify PostgreSQL is running
pg_isready

# Check connection
psql postgresql://localhost/podcast_whisperer -c "SELECT 1;"

# Verify pgvector extension
psql podcast_whisperer -c "SELECT * FROM pg_extension WHERE extname = 'vector';"
```

## Performance Tips

1. **Transcription**:
   - Use `medium` model for good balance of speed/accuracy
   - Enable GPU support in faster-whisper (requires CUDA)

2. **Embeddings**:
   - Run llama-server with GPU offload (`-ngl`)
   - Use quantized models (Q4_K_M) for faster inference

3. **Database**:
   - Create indexes on frequently queried columns
   - Use pgvector's HNSW index for large datasets

## GPU Acceleration

To enable GPU acceleration for much faster transcription:

### 1. Install CUDA-enabled dependencies
```bash
# Install CUDA toolkit (if not already installed)
# See: https://developer.nvidia.com/cuda-downloads

# Install PyTorch with CUDA support
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

# Reinstall faster-whisper to ensure CUDA support
pip install --force-reinstall faster-whisper
```

### 2. Update `.env` configuration
```env
# Enable GPU acceleration
WHISPER_DEVICE=cuda
WHISPER_COMPUTE_TYPE=float16  # Use float16 for GPU (faster, uses less VRAM)

# For CPU (default)
# WHISPER_DEVICE=cpu
# WHISPER_COMPUTE_TYPE=int8
```

### 3. Verify GPU is detected
```bash
python -c "import torch; print(f'CUDA available: {torch.cuda.is_available()}'); print(f'GPU: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else \"N/A\"}')"
```

## Tech Stack

- **Backend**: FastAPI, PostgreSQL, pgvector
- **Frontend**: Astro, TypeScript, CSS
- **AI**: faster-whisper, llama.cpp
- **Embedding**: llama.cpp server with embedding support
- **Completion**: llama.cpp server with reasoning models

## License

MIT

## Contributing

Contributions welcome! Please feel free to submit issues and pull requests.

