"""Google Sheet ledger + email bridge, via a Google Apps Script web app (apps_script/Code.gs).

Every task write is queued and pushed to the 'Ledger' tab; every finding to the 'Findings' tab.
If SHEETS_WEBHOOK_URL is not set the bridge is disabled and the dashboard says so.
"""
import html as html_lib
import json
import os
import queue
import threading
import time
import urllib.parse
import urllib.request

from . import agents, config, db, timeutil

LEDGER_HEADERS = ["Task ID", "Timestamp", "Assigned By", "Agent Name", "Task Description", "Priority",
                  "Status", "Output / Result Link", "Completion Time", "Title", "Deadline",
                  "Blocked Reason", "Output Summary"]
FINDING_HEADERS = ["Finding ID", "Task ID", "Agent Name", "Control", "Severity", "Description",
                   "Recommendation", "Status", "QA Status", "Created"]

_q = queue.Queue()
_state = {"last_ok": None, "last_error": None, "pushed": 0}
_last_task_status = {}
_notified_findings = set()


def configured():
    return bool(config.SHEETS_WEBHOOK_URL)


def _auto_email_enabled():
    return os.getenv("AUTO_EMAIL_EVENTS", "true").strip().lower() in ("1", "true", "yes", "on")


def _post(payload, timeout=40):
    payload = dict(payload, secret=config.SHEETS_SECRET)
    req = urllib.request.Request(config.SHEETS_WEBHOOK_URL, data=json.dumps(payload).encode(),
                                 method="POST", headers={"content-type": "text/plain;charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # Apps Script answers via a redirect
        out = json.loads(r.read().decode())
    if not out.get("ok"):
        raise RuntimeError(out.get("error", "bridge error"))
    return out


def _get(params, timeout=40):
    qs = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in dict(params, secret=config.SHEETS_SECRET).items())
    with urllib.request.urlopen(f"{config.SHEETS_WEBHOOK_URL}?{qs}", timeout=timeout) as r:
        out = json.loads(r.read().decode())
    if not out.get("ok"):
        raise RuntimeError(out.get("error", "bridge error"))
    return out


def task_row(t):
    link = f"{config.PUBLIC_URL}/#task={t['id']}"
    return {
        "Task ID": t["id"], "Timestamp": t["created_at"], "Assigned By": t["assigned_by"],
        "Agent Name": agents.agent_name(t["agent_id"]), "Task Description": t["description"],
        "Priority": t["priority"], "Status": t["status"],
        "Output / Result Link": link if t["status"] in ("Completed", "Blocked") or t.get("output") else "",
        "Completion Time": t["completed_at"] or "", "Title": t["title"], "Deadline": t["deadline"] or "",
        "Blocked Reason": t["blocked_reason"] or "", "Output Summary": (t["summary"] or "")[:1000],
    }


def finding_row(f):
    return {
        "Finding ID": f["id"], "Task ID": f["task_id"], "Agent Name": agents.agent_name(f["agent_id"]),
        "Control": f["control"], "Severity": f["severity"], "Description": f["description"],
        "Recommendation": f["recommendation"], "Status": f["status"], "QA Status": f["qa_status"],
        "Created": f["created_at"],
    }


def enqueue_task(tid, notify=True):
    if configured():
        _q.put(("task", tid, 0, notify))


def enqueue_finding(fid, notify=True):
    if configured():
        _q.put(("finding", fid, 0, notify))


def _maybe_notify_task(t):
    if not _auto_email_enabled():
        return
    tid = t["id"]
    status_val = t["status"]
    prev = _last_task_status.get(tid)
    if prev == status_val:
        return
    _last_task_status[tid] = status_val
    if status_val not in ("Queued", "In Progress", "Completed", "Blocked"):
        return

    agent = agents.agent_name(t["agent_id"])
    link = f"{config.PUBLIC_URL}/#task={tid}"
    subject = f"[CyberComply] Task {status_val}: {t['title']} ({tid})"
    detail = t.get("blocked_reason") if status_val == "Blocked" else (t.get("summary") or t.get("description") or "")
    text = (
        f"Task {tid} is now {status_val}.\n"
        f"Title: {t['title']}\n"
        f"Agent: {agent}\n"
        f"Priority: {t['priority']}\n"
        f"Assigned By: {t['assigned_by']}\n"
        f"Details: {detail[:500]}\n"
        f"Dashboard Link: {link}\n"
    )
    html_body = (
        f"<h3>CyberComply Activity Alert: Task {html_lib.escape(status_val)}</h3>"
        f"<p><b>Task:</b> {html_lib.escape(t['title'])} (<code>{html_lib.escape(tid)}</code>)<br>"
        f"<b>Agent:</b> {html_lib.escape(agent)} | <b>Priority:</b> {html_lib.escape(t['priority'])}<br>"
        f"<b>Assigned By:</b> {html_lib.escape(t['assigned_by'])}</p>"
        f"<p>{html_lib.escape(detail[:500])}</p>"
        f"<p><a href='{html_lib.escape(link)}'>Open in CyberComply Dashboard</a></p>"
    )
    try:
        send_email(subject, html_body, text)
    except Exception as e:
        print(f"[sheets] event email failed (task {tid}): {e}")


def _maybe_notify_finding(f):
    if not _auto_email_enabled():
        return
    fid = f["id"]
    if fid in _notified_findings:
        return
    _notified_findings.add(fid)

    agent = agents.agent_name(f["agent_id"])
    link = f"{config.PUBLIC_URL}/#task={f['task_id']}"
    subject = f"[CyberComply] New {f['severity']} Finding: {f['control']} ({fid})"
    text = (
        f"New compliance finding logged ({fid}) for task {f['task_id']}.\n"
        f"Agent: {agent}\n"
        f"Control: {f['control']} | Severity: {f['severity']}\n"
        f"Description: {f['description']}\n"
        f"Recommendation: {f['recommendation']}\n"
        f"Dashboard Link: {link}\n"
    )
    html_body = (
        f"<h3>CyberComply Compliance Finding: {html_lib.escape(f['severity'])}</h3>"
        f"<p><b>Finding ID:</b> <code>{html_lib.escape(fid)}</code> (Task <code>{html_lib.escape(f['task_id'])}</code>)<br>"
        f"<b>Agent:</b> {html_lib.escape(agent)} | <b>Control:</b> {html_lib.escape(f['control'])}</p>"
        f"<p><b>Issue:</b> {html_lib.escape(f['description'])}<br>"
        f"<b>Recommendation:</b> {html_lib.escape(f['recommendation'])}</p>"
        f"<p><a href='{html_lib.escape(link)}'>Review in CyberComply Dashboard</a></p>"
    )
    try:
        send_email(subject, html_body, text)
    except Exception as e:
        print(f"[sheets] event email failed (finding {fid}): {e}")


def _loop():
    while True:
        item = _q.get()
        kind, key, tries = item[0], item[1], item[2]
        notify = item[3] if len(item) > 3 else True
        try:
            if kind == "task":
                t = db.get_task(key)
                if t:
                    _post({"action": "upsert", "sheet": "Ledger", "headers": LEDGER_HEADERS,
                           "key": "Task ID", "row": task_row(t)})
                    if notify:
                        _maybe_notify_task(t)
            else:
                f = db.one("SELECT * FROM findings WHERE id=?", (key,))
                if f:
                    _post({"action": "upsert", "sheet": "Findings", "headers": FINDING_HEADERS,
                           "key": "Finding ID", "row": finding_row(f)})
                    if notify:
                        _maybe_notify_finding(f)
            _state.update(last_ok=timeutil.iso(), last_error=None, pushed=_state["pushed"] + 1)
        except Exception as e:
            _state["last_error"] = f"{type(e).__name__}: {e}"
            print(f"[sheets] push failed ({kind} {key}): {e}")
            if tries < 4:
                threading.Timer(10 * (tries + 1), lambda: _q.put((kind, key, tries + 1, notify))).start()


def start():
    db.task_listeners.append(enqueue_task)
    db.finding_listeners.append(enqueue_finding)
    if configured():
        threading.Thread(target=_loop, daemon=True, name="sheets-sync").start()


def status():
    return {"configured": configured(), "pending": _q.qsize(), **_state}


def push_all():
    """Re-send every task and finding (used by the 'Sync now' button) without flooding event emails."""
    for t in db.query("SELECT id FROM tasks"):
        enqueue_task(t["id"], notify=False)
    for f in db.query("SELECT id FROM findings"):
        enqueue_finding(f["id"], notify=False)


def restore_if_empty():
    """Free hosting tiers wipe local disk on restart. If the DB is empty but the Sheet has rows,
    rebuild the task/finding tables from the Sheet so the dashboard always matches the ledger."""
    if not configured() or db.one("SELECT 1 AS x FROM tasks LIMIT 1"):
        return 0
    name_to_id = {a["name"]: a["id"] for a in agents.AGENTS}
    restored = 0
    try:
        for r in _get({"action": "read", "sheet": "Ledger"}).get("rows", []):
            if not r.get("Task ID"):
                continue
            _last_task_status[r["Task ID"]] = r.get("Status") or "Queued"
            db.create_task(
                name_to_id.get(r.get("Agent Name"), "pm"), r.get("Title") or r.get("Task ID"),
                r.get("Task Description", ""), r.get("Priority") or "Medium", r.get("Assigned By") or "Boss",
                r.get("Deadline") or None, None, "restored", task_id=r["Task ID"],
                created_at=r.get("Timestamp") or timeutil.iso(), status=r.get("Status") or "Queued",
                completed_at=r.get("Completion Time") or None, blocked_reason=r.get("Blocked Reason") or None,
                summary=r.get("Output Summary") or None)
            restored += 1
        for r in _get({"action": "read", "sheet": "Findings"}).get("rows", []):
            if r.get("Finding ID"):
                _notified_findings.add(r["Finding ID"])
                db.add_finding(r.get("Task ID"), name_to_id.get(r.get("Agent Name"), "pm"), r.get("Control", ""),
                               r.get("Severity", "LOW"), r.get("Description", ""), r.get("Recommendation", ""),
                               finding_id=r["Finding ID"], status=r.get("Status") or "OPEN",
                               qa_status=r.get("QA Status") or "pending", created_at=r.get("Created"))
    except Exception as e:
        print(f"[sheets] restore failed: {e}")
    return restored


def send_email(subject, html, text):
    """Ask the Apps Script bridge to email the Boss (recipient is configured inside the script)."""
    if not configured():
        raise RuntimeError("SHEETS_WEBHOOK_URL is not configured")
    return _post({"action": "email", "subject": subject, "html": html, "text": text})

