#!/usr/bin/env bash
set -e
echo "[CyberComply] Setting up Python virtual environment..."
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Please update passwords/keys in .env before running."
fi
echo "[CyberComply] Setup complete! Run ./run.sh to start the app."
