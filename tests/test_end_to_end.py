"""End-to-end proof: login roles, task workflow, QA hand-off, blocked flow, reports, chat, CSV.
Run:  python tests/test_end_to_end.py        (uses a mock LLM, so no API key or internet is needed)"""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import mock_llm  # noqa: E402

mock_srv, mock_url = mock_llm.start()
os.environ.update(DB_PATH=os.path.join(tempfile.mkdtemp(), "t.db"), MIN_WORK_SECONDS="0.2", WORKER_POLL_SECONDS="0.2",
                  ANTHROPIC_API_KEY="test", ANTHROPIC_BASE_URL=mock_url, OWNER_PASSWORD="o-pass", USER_PASSWORD="u-pass",
                  AUDITOR_PASSWORD="a-pass", AGENCY_TZ="UTC")

import server  # noqa: E402
from cybercomply import config, db  # noqa: E402

app = server.create_server(0)
threading.Thread(target=app.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{app.server_port}"
passed = failed = 0


def call(method, path, body=None, cookie=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            ct = r.headers.get("Content-Type", "")
            return r.status, (json.loads(raw) if "json" in ct else raw.decode("utf-8-sig")), r.headers
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), e.headers


def login(u, p):
    s, b, h = call("POST", "/api/login", {"username": u, "password": p})
    return s, (h.get("Set-Cookie", "").split(";")[0] if s == 200 else None)


def check(name, cond, detail=""):
    global passed, failed
    cond = bool(cond)
    passed += cond
    failed += (not cond)
    print(("PASS  " if cond else "FAIL  ") + name + (f"   [{detail}]" if detail and not cond else ""))


# 1. authentication & roles -------------------------------------------------------------------
check("unauthenticated API call is rejected (401)", call("GET", "/api/tasks")[0] == 401)
check("wrong password is rejected", login("owner", "nope")[0] == 401)
so, owner = login("owner", "o-pass"); su, user = login("user", "u-pass"); sa, auditor = login("auditor", "a-pass")
check("owner, user and auditor can all sign in", so == su == sa == 200)
check("auditor (read-only) cannot create a task -> 403", call("POST", "/api/tasks", {"agent": "iam", "title": "x"}, auditor)[0] == 403)
check("user cannot export CSV -> 403", call("GET", "/api/export/tasks.csv", cookie=user)[0] == 403)
check("auditor can view the board", call("GET", "/api/tasks", cookie=auditor)[0] == 200)

# 2. assign tasks ---------------------------------------------------------------------------------
def mk(agent, title, desc="", prio="Medium", cookie=owner):
    s, b, _ = call("POST", "/api/tasks", {"agent": agent, "title": title, "description": desc or title, "priority": prio,
                                          "deadline": "2030-01-01"}, cookie)
    assert s == 200, (s, b)
    return b["id"]

pm = mk("pm", "Run SOC 2 readiness review", prio="High")
ids = {a: mk(a, f"{a} review", "sample evidence", "High") for a in ("iam", "cloud", "vendor", "code")}
pol = mk("policy", "Draft access policy", cookie=user)
blocked = mk("iam", "Review offboarding NEEDS_INPUT")
check("task validation rejects unknown employee", call("POST", "/api/tasks", {"agent": "ghost", "title": "x"}, owner)[0] == 400)

# 3. wait for the agents --------------------------------------------------------------------------
deadline = time.time() + 60
while time.time() < deadline:
    c = call("GET", "/api/tasks", cookie=owner)[1]["counts"]
    if c["Queued"] == 0 and c["In Progress"] == 0 and c["total"] > 8:
        break
    time.sleep(0.5)
tasks = call("GET", "/api/tasks", cookie=owner)[1]["tasks"]
by = {t["id"]: t for t in tasks}
check("all agents finished their queues", c["Queued"] == 0 and c["In Progress"] == 0, str(c))
check("normal tasks Completed", all(by[i]["status"] == "Completed" for i in [pm, pol, *ids.values()]))
check("task with missing input is Blocked with a reason", by[blocked]["status"] == "Blocked" and "need" in by[blocked]["blocked_reason"].lower())
check("PM decomposed its task into sub-tasks", sum(1 for t in tasks if t["source"] == "pm" and t["assigned_by"] == "PM Orchestrator") == 2)
qa = [t for t in tasks if t["agent_id"] == "qa"]
auditor_tasks_with_findings = {f["task_id"] for f in db.query("SELECT task_id FROM findings WHERE agent_id IN ('iam','cloud','vendor','code')")}
qa_parents = {t["parent_id"] for t in qa}
check("every auditor task with findings was handed to QA automatically (incl. the PM's sub-task)",
      auditor_tasks_with_findings == qa_parents and len(qa) == 5 and all(t["assigned_by"] != "Boss" for t in qa) and all(t["status"] == "Completed" for t in qa),
      f"{len(qa)} qa tasks; parents {sorted(qa_parents)} vs {sorted(auditor_tasks_with_findings)}")
fs = call("GET", "/api/findings", cookie=owner)[1]["findings"]
allf = db.query("SELECT * FROM findings")
check("QA confirmed some findings and rejected false positives", any(f["qa_status"] == "confirmed" for f in allf) and any(f["status"] == "FALSE_POSITIVE" for f in allf))
check("rejected false positives are hidden from findings list", len(fs) < len(allf))
st = call("GET", f"/api/tasks/{ids['iam']}", cookie=owner)[1]
check("task detail has output, findings and timestamps", st["task"]["output"] and st["findings"] and st["task"]["started_at"] and st["task"]["completed_at"])

# 4. requeue (owner only) -------------------------------------------------------------------------
check("user cannot re-queue (403)", call("POST", f"/api/tasks/{blocked}/requeue", {}, user)[0] == 403)
check("owner can re-queue a blocked task", call("POST", f"/api/tasks/{blocked}/requeue", {"note": "ok"}, owner)[1]["status"] == "Queued")

# 5. employees + reports --------------------------------------------------------------------------
ag = call("GET", "/api/agents", cookie=owner)[1]["agents"]
check("employee overview returns exactly 8 employees", len(ag) == 8)
rep = call("GET", "/api/reports/agency?period=week", cookie=owner)[1]
n_done = db.one("SELECT COUNT(*) n FROM tasks WHERE status='Completed'")["n"]
check("agency report matches the database", rep["tasks_completed"] == n_done, f"{rep['tasks_completed']} vs {n_done}")
check("per-employee report covers 8 employees", len(rep["agents"]) == 8)
s, csv_text, _ = call("GET", "/api/export/tasks.csv", cookie=owner)
import csv as _csv, io as _io  # noqa: E402
rows = list(_csv.reader(_io.StringIO(csv_text)))
check("tasks CSV export row count matches", s == 200 and len(rows) - 1 == db.one("SELECT COUNT(*) n FROM tasks")["n"], f"{len(rows)-1} rows")
check("daily email HTML renders", "Completed today" in call("GET", "/api/report/daily", cookie=owner)[1])

# 6. chat: LLM path (mock), then rule-based fallback -------------------------------------------------
time.sleep(1.5)
r = call("POST", "/api/chat/pm", {"message": "How many tasks are currently running?"}, owner)[1]["reply"]
check("PM chat (LLM tool path) answers from live data", "Live data says" in r and '"total"' in r, r[:100])
config.LLM_API_KEY = ""                                              # force the rule-based fallback
c = call("GET", "/api/tasks", cookie=owner)[1]["counts"]
r = call("POST", "/api/chat/pm", {"message": "How many tasks are currently running?"}, owner)[1]["reply"]
check("fallback: running count equals dashboard count", f"**{c['In Progress']}** running" in r, r[:80])
r = call("POST", "/api/chat/pm", {"message": "Which tasks are blocked, and why?"}, owner)[1]["reply"]
bl = [t for t in call("GET", "/api/tasks?status=Blocked", cookie=owner)[1]["tasks"]]
check("fallback: blocked tasks list matches", all(t["id"] in r for t in bl) and (bl or "none" in r))
r = call("POST", "/api/chat/pm", {"message": "Which employee completed the most tasks this week?"}, owner)[1]["reply"]
top = db.query("SELECT agent_id, COUNT(*) n FROM tasks WHERE status='Completed' GROUP BY agent_id ORDER BY n DESC LIMIT 1")[0]
from cybercomply import agents  # noqa: E402
check("fallback: top performer is correct", agents.agent_name(top["agent_id"]) in r, r[:120])
r = call("POST", "/api/chat/pm", {"message": "What is the status of the audit team? How many findings were logged today?"}, owner)[1]["reply"]
nf = len(call("GET", "/api/findings?period=today", cookie=owner)[1]["findings"])
check("fallback: findings today equals dashboard", f"**{nf}**" in r, r[:120])
before = db.one("SELECT COUNT(*) n FROM tasks")["n"]
r = call("POST", "/api/chat/pm", {"message": "Assign a new task to the Policy Writer: write 3 policies for access control, due tomorrow"}, owner)[1]["reply"]
check("chat can create a task", db.one("SELECT COUNT(*) n FROM tasks")["n"] == before + 1 and "Created" in r, r[:100])
r = call("POST", "/api/chat/pm", {"message": "Assign a new task to the IAM Auditor: do something"}, auditor)[1]["reply"]
check("read-only auditor cannot create tasks through chat", db.one("SELECT COUNT(*) n FROM tasks")["n"] == before + 1)
hist = call("GET", "/api/chat/pm", cookie=owner)[1]["messages"]
check("chat history is saved", len(hist) >= 14, str(len(hist)))
r = call("POST", "/api/chat/iam", {"message": "What is your status?"}, owner)[1]["reply"]
check("chat with an individual employee works", "IAM Auditor" in r, r[:80])

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
