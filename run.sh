#!/usr/bin/env bash
set -e
if [ ! -d .venv ]; then
  echo "Virtual environment not found. Run ./setup.sh first."
  exit 1
fi
source .venv/bin/activate
echo "[CyberComply] Starting server on http://localhost:8000 ..."
python server.py
