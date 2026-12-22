# Installation Guide - CyberComply Agency

## System Requirements
- Python 3.10+ (tested on 3.11)
- OS tested: Windows 10/11, macOS, Linux (Ubuntu)
- Default Port: 8000
- Optional: Docker Desktop

## 1. One-Command Installation
- Windows: run `setup.bat` then `run.bat`
- macOS / Linux: run `chmod +x setup.sh run.sh && ./setup.sh && ./run.sh`

## 2. Docker Method
- Copy `.env.example` to `.env` and run `docker compose up --build`

## 3. Verification
- Health endpoint: `curl http://localhost:8000/api/health` -> `{"ok": true, "llm": true, "sheets": true, "worker": true}`
- Web UI: open `http://localhost:8000`
- Automated tests: `pytest -v`

## 4. Troubleshooting
- Python not found -> Install Python 3.11 and check Add Python to PATH.
- Port 8000 in use -> Set `PORT=8080` in `.env`.
- Google Sheet error -> Verify `SHEETS_WEBHOOK_URL` and `SHEETS_SECRET` in `.env`.
- Auditor Ledger blank -> Hard refresh (`Ctrl + Shift + R`) and check browser Console (`F12`).
- Client Request stuck as Blocked -> Confirm `latestForClientTask` preserves `Completed` status.
