"""Central configuration. Everything comes from environment variables (or a local .env file)."""
import os
import secrets
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _load_dotenv():
    f = BASE / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def env(key, default=""):
    return os.environ.get(key, default)


PORT = int(env("PORT", "8000"))
DB_PATH = env("DB_PATH", str(BASE / "data" / "cybercomply.db"))
TZ = env("AGENCY_TZ", "UTC")                       # e.g. Asia/Kolkata, Europe/Riga
PUBLIC_URL = env("PUBLIC_URL", f"http://localhost:{PORT}").rstrip("/")

# --- Logins: owner (the Boss), user, auditor ------------------------------------
# Set OWNER_PASSWORD / USER_PASSWORD / AUDITOR_PASSWORD in the environment.
# Any password left unset is generated at startup and printed in the server log.
GENERATED = {}


def _account(role, default_name, display):
    name = env(f"{role.upper()}_USERNAME", default_name)
    pw = env(f"{role.upper()}_PASSWORD") or (env("BOSS_PASSWORD") if role == "owner" else "")
    if not pw:
        pw = secrets.token_urlsafe(9)
        GENERATED[role] = pw
    return {"username": name, "password": pw, "role": role, "display": display}


USERS = [_account("owner", "owner", "Boss"),
         _account("user", "user", "Team User"),
         _account("auditor", "auditor", "Auditor")]
SECRET_KEY = env("SECRET_KEY") or secrets.token_hex(32)
SESSION_HOURS = int(env("SESSION_HOURS", "24"))

# --- LLM (Anthropic Messages API, called over plain HTTPS) -------------------
LLM_API_KEY = env("ANTHROPIC_API_KEY")
LLM_MODEL = env("ANTHROPIC_MODEL", "claude-sonnet-5-5")
LLM_BASE_URL = env("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
LLM_TIMEOUT = int(env("LLM_TIMEOUT", "90"))

# --- Google Sheets + email bridge (Google Apps Script web app) ---------------
SHEETS_WEBHOOK_URL = env("SHEETS_WEBHOOK_URL")
SHEETS_SECRET = env("SHEETS_SECRET")
REPORT_TOKEN = env("REPORT_TOKEN")                 # lets Apps Script fetch the daily report

# --- Worker -------------------------------------------------------------------
WORKER_ENABLED = env("WORKER_ENABLED", "1") == "1"
WORKER_POLL_SECONDS = float(env("WORKER_POLL_SECONDS", "3"))
MIN_WORK_SECONDS = float(env("MIN_WORK_SECONDS", "6"))   # keeps "In Progress" visible on screen
