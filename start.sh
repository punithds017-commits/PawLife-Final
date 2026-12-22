#!/bin/bash
# PawLife quick-start for macOS / Linux
# Requirements: Python 3.9 or newer

set -e
cd "$(dirname "$0")"
echo "=== PawLife setup ==="

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install Python 3.9+ from https://python.org"
    exit 1
fi

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate
source venv/bin/activate

echo "Installing dependencies..."
pip install -r requirements.txt --quiet

# Copy .env.example to .env if .env doesn't exist
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ".env created from .env.example — edit it to add optional API keys."
fi

echo ""
echo "=== Starting PawLife ==="
echo "Open http://127.0.0.1:5000 in your browser"
echo "Press Ctrl+C to stop."
echo ""

python app.py
