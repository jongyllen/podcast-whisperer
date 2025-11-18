#!/bin/bash
# Quick start script for Podcast Whisperer

echo "🎙️  Starting Podcast Whisperer"
echo ""

# Check if venv exists
if [ ! -d "venv" ]; then
    echo "❌ Virtual environment not found. Please run setup first:"
    echo "   python3 -m venv venv"
    echo "   source venv/bin/activate"
    echo "   pip install -r requirements.txt"
    exit 1
fi

# Check if frontend is built
if [ ! -d "frontend/dist" ]; then
    echo "❌ Frontend not built. Building now..."
    cd frontend
    npm run build
    cd ..
fi

# Check if llama-server is running
if ! curl -s http://localhost:8080/health > /dev/null 2>&1; then
    echo "⚠️  Warning: llama-server doesn't seem to be running on port 8080"
    echo "   Start it with: llama-server -m model.gguf --embedding --port 8080"
    echo ""
fi

# Check if PostgreSQL is running
if ! pg_isready > /dev/null 2>&1; then
    echo "⚠️  Warning: PostgreSQL doesn't seem to be running"
    echo ""
fi

echo "✓ Starting web server..."
echo ""
echo "📡 Server will start at: http://localhost:8000"
echo "💡 To process audio files, use: ./venv/bin/python cli.py process audio.mp3"
echo ""

# Start the server
source venv/bin/activate
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

