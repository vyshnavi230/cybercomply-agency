"""SQLite storage. One shared connection guarded by a lock (autocommit)."""
import sqlite3
import threading
from pathlib import Path

from . import config, timeutil

_lock = threading.RLock()
_conn = None
task_listeners = []      # callables(task_id) fired after every task write (Sheet sync hooks in here)
finding_listeners = []   # callables(finding_id)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  assigned_by TEXT NOT NULL,
  agent_id TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  priority TEXT NOT NULL DEFAULT 'Medium',
  status TEXT NOT NULL DEFAULT 'Queued',
  deadline TEXT,
  summary TEXT,
  output TEXT,
  blocked_reason TEXT,
  started_at TEXT,
  completed_at TEXT,
  parent_id TEXT,
  source TEXT NOT NULL DEFAULT 'dashboard'
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_agent ON tasks(agent_id);

CREATE TABLE IF NOT EXISTS findings (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL,
  agent_id TEXT NOT NULL,
  control TEXT NOT NULL,
  severity TEXT NOT NULL,
  description TEXT NOT NULL,
  recommendation TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'OPEN',          -- OPEN | RESOLVED | FALSE_POSITIVE
  qa_status TEXT NOT NULL DEFAULT 'pending',    -- pending | confirmed | rejected
  qa_note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread TEXT NOT NULL,
  role TEXT NOT NULL,                           -- user | assistant
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_thread ON chat_messages(thread, id);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  agent_id TEXT,
  message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def conn():
    global _conn
    if _conn is None:
        Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(config.DB_PATH, check_same_thread=False, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        c.executescript(SCHEMA)
        _conn = c
    return _conn


def query(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, args=()):
    rows = query(sql, args)
    return rows[0] if rows else None


def run(sql, args=()):
    with _lock:
        return conn().execute(sql, args).lastrowid


def _next_id(prefix, table, width):
    with _lock:
        row = one(f"SELECT MAX(CAST(SUBSTR(id, {len(prefix) + 2}) AS INTEGER)) AS n FROM {table} "
                  f"WHERE id LIKE ?", (prefix + "-%",))
        return f"{prefix}-{(row['n'] or 0) + 1:0{width}d}"


# ---- tasks -------------------------------------------------------------------
TASK_FIELDS = ["created_at", "assigned_by", "agent_id", "title", "description", "priority", "status",
               "deadline", "summary", "output", "blocked_reason", "started_at", "completed_at",
               "parent_id", "source"]


def create_task(agent_id, title, description="", priority="Medium", assigned_by="Boss",
                deadline=None, parent_id=None, source="dashboard", task_id=None, created_at=None,
                status="Queued", **extra):
    with _lock:
        tid = task_id or _next_id("T", "tasks", 4)
        row = {"created_at": created_at or timeutil.iso(), "assigned_by": assigned_by,
               "agent_id": agent_id, "title": title, "description": description,
               "priority": priority, "status": status, "deadline": deadline,
               "parent_id": parent_id, "source": source}
        row.update({k: v for k, v in extra.items() if k in TASK_FIELDS})
        cols = ["id"] + list(row)
        conn().execute(f"INSERT INTO tasks ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                       [tid] + list(row.values()))
    _fire(task_listeners, tid)
    return get_task(tid)


def get_task(tid):
    return one("SELECT * FROM tasks WHERE id=?", (tid,))


def update_task(tid, **fields):
    fields = {k: v for k, v in fields.items() if k in TASK_FIELDS}
    if not fields:
        return get_task(tid)
    sets = ",".join(f"{k}=?" for k in fields)
    run(f"UPDATE tasks SET {sets} WHERE id=?", list(fields.values()) + [tid])
    _fire(task_listeners, tid)
    return get_task(tid)


# ---- findings ----------------------------------------------------------------
def add_finding(task_id, agent_id, control, severity, description, recommendation="",
                finding_id=None, **extra):
    with _lock:
        fid = finding_id or _next_id("F", "findings", 4)
        conn().execute(
            "INSERT INTO findings (id,task_id,agent_id,control,severity,description,recommendation,"
            "status,qa_status,qa_note,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (fid, task_id, agent_id, control, severity, description, recommendation,
             extra.get("status", "OPEN"), extra.get("qa_status", "pending"), extra.get("qa_note"),
             extra.get("created_at") or timeutil.iso()))
    _fire(finding_listeners, fid)
    return one("SELECT * FROM findings WHERE id=?", (fid,))


def update_finding(fid, **fields):
    allowed = {"status", "qa_status", "qa_note"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if fields:
        sets = ",".join(f"{k}=?" for k in fields)
        run(f"UPDATE findings SET {sets} WHERE id=?", list(fields.values()) + [fid])
        _fire(finding_listeners, fid)
    return one("SELECT * FROM findings WHERE id=?", (fid,))


# ---- events / chat -----------------------------------------------------------
def log_event(agent_id, message):
    run("INSERT INTO events (ts, agent_id, message) VALUES (?,?,?)", (timeutil.iso(), agent_id, message))


def add_chat(thread, role, content):
    run("INSERT INTO chat_messages (thread, role, content, created_at) VALUES (?,?,?,?)",
        (thread, role, content, timeutil.iso()))


def chat_history(thread, limit=200):
    rows = query("SELECT * FROM chat_messages WHERE thread=? ORDER BY id DESC LIMIT ?", (thread, limit))
    return list(reversed(rows))


def _fire(listeners, key):
    for fn in list(listeners):
        try:
            fn(key)
        except Exception as e:  # never let a sync hook break a write
            print(f"[db] listener error: {e}")
