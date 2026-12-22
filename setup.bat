@echo off
echo [CyberComply] Setting up Python virtual environment...
python -m venv .venv
if errorlevel 1 (
    echo ERROR: Python not found. Install Python 3.10+ and add it to PATH.
    exit /b 1
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env (
    copy .env.example .env
    echo Created .env from .env.example. Please update passwords/keys in .env before running.
)
echo [CyberComply] Setup complete! Run run.bat to start the app.
