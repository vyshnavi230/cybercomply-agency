@echo off
if not exist .venv (
    echo Virtual environment not found. Run setup.bat first.
    exit /b 1
)
call .venv\Scripts\activate.bat
echo [CyberComply] Starting server on http://localhost:8000 ...
python server.py
