#!/usr/bin/env python3
"""CyberComply Boss Command Center: web server + API (standard library only).  Run: python server.py"""
import json
import mimetypes
import re
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cybercomply import agents, auth, chat, config, db, queries, sheets, timeutil, worker

STATIC = Path(__file__).parent / "static"
ROUTES = []


def route(method, pattern, perm=None):
    """perm: None = public, 'auth' = any signed-in user, otherwise a permission name."""
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), perm, fn))
        return fn
    return deco


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Req:
    def __init__(self, handler, match, user, query, body):
        self.h, self.m, self.user, self.q, self.body = handler, match, user, query, body

    def arg(self, name, default=None):
        v = self.q.get(name, [default])[0]
        return v if v != "" else default


# ---- public ------------------------------------------------------------------------------------
@route("GET", "/api/health")
def health(r):
    return {"ok": True, "time": timeutil.iso(), "llm": bool(config.LLM_API_KEY),
            "sheets": sheets.configured(), "worker": config.WORKER_ENABLED}


@route("POST", "/api/login")
def login(r):
    ip = r.h.headers.get("X-Forwarded-For", r.h.client_address[0]).split(",")[0].strip()
    user, err = auth.login((r.body or {}).get("username"), (r.body or {}).get("password"), ip)
    if not user:
        raise ApiError(401, err)
    secure = "; Secure" if r.h.headers.get("X-Forwarded-Proto") == "https" else ""
    r.h.extra_headers.append(("Set-Cookie", f"session={auth.make_cookie(user)}; HttpOnly; SameSite=Lax; Path=/; "
                                            f"Max-Age={config.SESSION_HOURS * 3600}{secure}"))
    return auth.public(user)


@route("POST", "/api/logout")
def logout(r):
    r.h.extra_headers.append(("Set-Cookie", "session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"))
    return {"ok": True}


@route("GET", "/api/me", "auth")
def me(r):
    return auth.public(r.user)


# ---- agents / tasks -----------------------------------------------------------------------------
@route("GET", "/api/agents", "view")
def api_agents(r):
    return {"agents": queries.agent_overview(), "counts": queries.task_counts()}


@route("GET", "/api/tasks", "view")
def api_tasks(r):
    try:
        return {"tasks": queries.list_tasks(agent=r.arg("agent"), status=r.arg("status"), priority=r.arg("priority"),
                                            date=r.arg("date"), q=r.arg("q")), "counts": queries.task_counts()}
    except ValueError:
        raise ApiError(400, "date must be YYYY-MM-DD")


@route("POST", "/api/tasks", "assign")
def api_create_task(r):
    b = r.body or {}
    out = chat.create_task({"agent": b.get("agent"), "title": b.get("title"), "description": b.get("description"),
                            "priority": b.get("priority"), "deadline": b.get("deadline")}, r.user["display"])
    if out.get("error"):
        raise ApiError(400, out["error"])
    db.update_task(out["id"], source="dashboard")
    return queries._decorate(db.get_task(out["id"]))


@route("GET", r"/api/tasks/(T-\d+)", "view")
def api_task(r):
    t = db.get_task(r.m.group(1))
    if not t:
        raise ApiError(404, "Task not found")
    return {"task": queries._decorate(t),
            "findings": queries.findings_list_for(t["id"]),
            "children": [queries._decorate(c) for c in db.query("SELECT * FROM tasks WHERE parent_id=?", (t["id"],))],
            "parent": db.get_task(t["parent_id"]) if t["parent_id"] else None}


@route("POST", r"/api/tasks/(T-\d+)/requeue", "manage")
def api_requeue(r):
    t = db.get_task(r.m.group(1))
    if not t:
        raise ApiError(404, "Task not found")
    if t["status"] != "Blocked":
        raise ApiError(400, "Only blocked tasks can be re-queued")
    extra = (r.body or {}).get("note")
    desc = t["description"] + (f"\n\nBOSS UPDATE: {extra}" if extra else "")
    db.log_event(t["agent_id"], f"Boss re-queued {t['id']}")
    return queries._decorate(db.update_task(t["id"], status="Queued", blocked_reason=None, description=desc, started_at=None))


# ---- findings / events -------------------------------------------------------------------------
@route("GET", "/api/findings", "view")
def api_findings(r):
    return {"findings": queries.findings_list(severity=r.arg("severity"), status=r.arg("status"), period=r.arg("period"))}


@route("POST", r"/api/findings/(F-\d+)/status", "manage")
def api_finding_status(r):
    status = ((r.body or {}).get("status") or "").upper()
    if status not in ("OPEN", "RESOLVED"):
        raise ApiError(400, "status must be OPEN or RESOLVED")
    if not db.one("SELECT 1 AS x FROM findings WHERE id=?", (r.m.group(1),)):
        raise ApiError(404, "Finding not found")
    return db.update_finding(r.m.group(1), status=status)


@route("GET", "/api/events", "view")
def api_events(r):
    rows = db.query("SELECT * FROM events ORDER BY id DESC LIMIT 60")
    for e in rows:
        e["agent_name"] = agents.agent_name(e["agent_id"]) if e["agent_id"] else ""
    return {"events": rows}


# ---- reports -------------------------------------------------------------------------------------
def _period(r):
    p = r.arg("period", "today")
    if p not in ("today", "week"):
        raise ApiError(400, "period must be today or week")
    return p


@route("GET", "/api/reports/agency", "view")
def api_report_agency(r):
    return queries.agency_report(_period(r))


@route("GET", "/api/reports/agents", "view")
def api_report_agents(r):
    return {"agents": queries.agent_reports(_period(r))}


@route("GET", r"/api/export/(tasks|findings|agents)\.csv", "export")
def api_export(r):
    kind = r.m.group(1)
    if kind == "tasks":
        data = queries.tasks_csv()
    elif kind == "findings":
        data = queries.findings_csv()
    else:
        data = queries.agents_csv(_period(r))
    return Raw(data.encode("utf-8-sig"), "text/csv; charset=utf-8",
               {"Content-Disposition": f'attachment; filename="cybercomply-{kind}-{timeutil.local_today()}.csv"'})


# ---- chat ----------------------------------------------------------------------------------------
def _thread(r):
    t = r.m.group(1)
    if t not in agents.BY_ID:
        raise ApiError(404, "Unknown chat thread")
    return t


@route("GET", r"/api/chat/([a-z]+)", "chat")
def api_chat_history(r):
    return {"thread": _thread(r), "messages": db.chat_history(_thread(r))}


@route("POST", r"/api/chat/([a-z]+)", "chat")
def api_chat_send(r):
    thread = _thread(r)
    text = ((r.body or {}).get("message") or "").strip()
    if not text:
        raise ApiError(400, "Message is empty")
    db.add_chat(thread, "user", text[:2000])
    answer = chat.reply(thread, text[:2000], r.user)
    db.add_chat(thread, "assistant", answer)
    return {"reply": answer}


# ---- sheet + email ---------------------------------------------------------------------------------
@route("GET", "/api/sheet/status", "view")
def api_sheet_status(r):
    return sheets.status()


@route("POST", "/api/sheet/sync", "manage")
def api_sheet_sync(r):
    if not sheets.configured():
        raise ApiError(400, "SHEETS_WEBHOOK_URL is not configured")
    sheets.push_all()
    return sheets.status()


@route("GET", "/api/report/daily")
def api_daily(r):
    token = r.arg("token")
    if not (config.REPORT_TOKEN and token == config.REPORT_TOKEN) and not auth.can(r.user, "view"):
        raise ApiError(401, "Sign in or provide the report token")
    subject, html_body, text = queries.daily_email(r.arg("period", "today"))
    if r.arg("format") == "json":
        return {"subject": subject, "html": html_body, "text": text}
    return Raw(html_body.encode(), "text/html; charset=utf-8")


@route("POST", "/api/report/send", "manage")
def api_send_report(r):
    subject, html_body, text = queries.daily_email("today")
    try:
        sheets.send_email(subject, html_body, text)
    except Exception as e:
        raise ApiError(502, f"Email bridge failed: {e}")
    return {"ok": True, "subject": subject}


class Raw:
    def __init__(self, body, ctype, headers=None):
        self.body, self.ctype, self.headers = body, ctype, headers or {}


# ---- HTTP plumbing ---------------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "CyberComply"

    def log_message(self, fmt, *a):
        if "/api/events" not in (str(a[0]) if a else "") and "/api/agents" not in (str(a[0]) if a else ""):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))

    def _user(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "session":
                return auth.user_from_cookie(v)
        return None

    def _send(self, status, body, ctype, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        for k, v in self.extra_headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, default=str).encode(), "application/json")

    def _static(self, path):
        rel = "index.html" if path in ("/", "") else path.removeprefix("/static/").lstrip("/")
        f = (STATIC / rel).resolve()
        if STATIC.resolve() not in f.parents and f != STATIC.resolve() or not f.is_file():
            return self._json(404, {"error": "Not found"})
        self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def _dispatch(self, method):
        self.extra_headers = []
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            return self._static(url.path) if method == "GET" else self._json(405, {"error": "Method not allowed"})
        body = None
        if method == "POST":
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._json(415, {"error": "Content-Type must be application/json"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 200_000:
                return self._json(413, {"error": "Body too large"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._json(400, {"error": "Invalid JSON"})
        user = self._user()
        for m, pattern, perm, fn in ROUTES:
            mt = pattern.match(url.path)
            if m != method or not mt:
                continue
            try:
                if perm == "auth" and not user:
                    raise ApiError(401, "Not signed in")
                if perm and perm != "auth":
                    if not user:
                        raise ApiError(401, "Not signed in")
                    if not auth.can(user, perm):
                        raise ApiError(403, f"Your role ({user['role']}) is not allowed to do this")
                out = fn(Req(self, mt, user, parse_qs(url.query), body))
                if isinstance(out, Raw):
                    return self._send(200, out.body, out.ctype, out.headers)
                return self._json(200, out)
            except ApiError as e:
                return self._json(e.status, {"error": e.message})
            except Exception as e:  # pragma: no cover
                import traceback; traceback.print_exc()
                return self._json(500, {"error": f"Server error: {e}"})
        self._json(404, {"error": "Not found"})

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")


def create_server(port=None):
    db.conn()
    sheets.start()
    restored = sheets.restore_if_empty()
    if restored:
        print(f"[startup] restored {restored} tasks from the Google Sheet ledger")
    worker.start()
    return ThreadingHTTPServer(("0.0.0.0", port if port is not None else config.PORT), Handler)


if __name__ == "__main__":
    srv = create_server()
    print(f"CyberComply running on http://localhost:{config.PORT}  (LLM: {'on' if config.LLM_API_KEY else 'OFF - set ANTHROPIC_API_KEY'}, "
          f"Sheet: {'on' if sheets.configured() else 'OFF'}, worker: {'on' if config.WORKER_ENABLED else 'off'})")
    for u in config.USERS:
        note = f"  <- generated, set {u['role'].upper()}_PASSWORD to fix it" if u["role"] in config.GENERATED else ""
        print(f"  login [{u['role']}] {u['username']} / {u['password'] if note else '(from environment)'}{note}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

