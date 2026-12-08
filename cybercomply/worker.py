"""Agent worker: employees pick up Queued tasks, work on them, and update status automatically."""
import threading
import time
import traceback

from . import agents, config, db, llm, timeutil

_ORDER = "CASE priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END"


def start():
    # Anything left "In Progress" by a previous crash goes back to the queue.
    for t in db.query("SELECT id FROM tasks WHERE status='In Progress'"):
        db.update_task(t["id"], status="Queued", started_at=None)
    if config.WORKER_ENABLED:
        threading.Thread(target=_loop, daemon=True, name="agent-worker").start()


def _loop():
    while True:
        try:
            tick()
        except Exception:
            traceback.print_exc()
        time.sleep(config.WORKER_POLL_SECONDS)


def tick():
    busy = {r["agent_id"] for r in db.query("SELECT agent_id FROM tasks WHERE status='In Progress'")}
    for a in agents.AGENTS:
        if a["id"] in busy:
            continue
        t = db.one(f"SELECT * FROM tasks WHERE status='Queued' AND agent_id=? ORDER BY {_ORDER}, created_at LIMIT 1",
                   (a["id"],))
        if t:
            t = db.update_task(t["id"], status="In Progress", started_at=timeutil.iso(), blocked_reason=None)
            db.log_event(a["id"], f"{a['name']} picked up {t['id']}: {t['title']}")
            threading.Thread(target=run_task, args=(t,), daemon=True).start()


def _context(agent_id):
    """Real data an agent may rely on, pulled from the database."""
    if agent_id not in ("policy", "evidence"):
        return "(none)"
    fs = db.query("SELECT * FROM findings WHERE qa_status!='rejected' ORDER BY created_at DESC LIMIT 40")
    done = db.query("SELECT id,agent_id,title,summary FROM tasks WHERE status='Completed' "
                    "ORDER BY completed_at DESC LIMIT 25")
    lines = ["FINDINGS (not rejected by QA):"]
    lines += [f"- {f['id']} [{f['severity']}] {f['control']} | {f['status']} | QA {f['qa_status']} | "
              f"{f['description']} -> {f['recommendation']}" for f in fs] or ["- none logged yet"]
    lines.append("COMPLETED TASKS:")
    lines += [f"- {t['id']} {agents.agent_name(t['agent_id'])}: {t['title']} :: {t['summary'] or ''}"
              for t in done] or ["- none yet"]
    return "\n".join(lines)


def run_task(t):
    a = agents.BY_ID[t["agent_id"]]
    started = time.time()
    try:
        user = (f"Today: {timeutil.local_today().isoformat()}\nTask {t['id']} (priority {t['priority']}, "
                f"deadline {t['deadline'] or 'none'}), assigned by {t['assigned_by']}\n"
                f"TITLE: {t['title']}\nDESCRIPTION:\n{t['description']}\n\nCONTEXT:\n{_context(a['id'])}")
        result = llm.json_complete(a["prompt"], user)
        remaining = config.MIN_WORK_SECONDS - (time.time() - started)
        if remaining > 0:
            time.sleep(remaining)
        _finish(t, a, result)
    except Exception as e:
        reason = str(e)[:300] if isinstance(e, llm.LLMError) else f"Unexpected error: {e}"[:300]
        db.update_task(t["id"], status="Blocked", blocked_reason=reason)
        db.log_event(a["id"], f"{t['id']} BLOCKED: {reason}")
        traceback.print_exc()


def _finish(t, a, r):
    if r.get("blocked"):
        reason = (r["blocked"].get("reason") if isinstance(r["blocked"], dict) else str(r["blocked"])) or "Needs more input"
        db.update_task(t["id"], status="Blocked", blocked_reason=reason[:500],
                       summary=(r.get("summary") or "")[:1000], output=r.get("deliverable") or None)
        db.log_event(a["id"], f"{t['id']} BLOCKED: {reason[:120]}")
        return

    created = []
    for f in (r.get("findings") or [])[:25]:
        sev = str(f.get("severity", "LOW")).upper()
        sev = sev if sev in agents.SEVERITIES else ("CRITICAL" if sev == "HIGH" else "LOW")
        created.append(db.add_finding(t["id"], a["id"], str(f.get("control", "Unspecified"))[:80], sev,
                                      str(f.get("description", ""))[:600], str(f.get("recommendation", ""))[:600]))

    if a["id"] == "pm":
        for s in (r.get("subtasks") or [])[:6]:
            aid = agents.resolve_agent(s.get("agent"))
            if aid and aid in agents.SPECIALISTS:
                pr = s.get("priority") if s.get("priority") in agents.PRIORITIES else t["priority"]
                st = db.create_task(aid, str(s.get("title", "Untitled"))[:140], str(s.get("description", "")),
                                    pr, assigned_by=a["name"], deadline=t["deadline"], parent_id=t["id"], source="pm")
                db.log_event("pm", f"PM created {st['id']} for {agents.agent_name(aid)}")

    if a["id"] == "qa":
        for v in (r.get("verdicts") or []):
            f = db.one("SELECT * FROM findings WHERE id=?", (str(v.get("finding_id", "")),))
            if f:
                rejected = str(v.get("verdict", "")).lower().startswith("reject")
                db.update_finding(f["id"], qa_status="rejected" if rejected else "confirmed",
                                  qa_note=str(v.get("reason", ""))[:400],
                                  **({"status": "FALSE_POSITIVE"} if rejected else {}))

    db.update_task(t["id"], status="Completed", completed_at=timeutil.iso(), blocked_reason=None,
                   summary=(r.get("summary") or "")[:1000], output=r.get("deliverable") or r.get("summary"))
    db.log_event(a["id"], f"{a['name']} completed {t['id']} ({len(created)} findings)")

    if a["id"] in agents.AUDITORS and created:       # hand-over: auditor -> QA Reviewer
        lines = "\n".join(f"- {f['id']} [{f['severity']}] {f['control']}: {f['description']}" for f in created)
        qt = db.create_task("qa", f"Validate findings from {t['id']}",
                            f"Validate these findings raised by {a['name']} in task {t['id']} ({t['title']}).\n"
                            f"{lines}\n\nORIGINAL DELIVERABLE:\n{(r.get('deliverable') or '')[:4000]}",
                            t["priority"], assigned_by=a["name"], parent_id=t["id"], source="handoff")
        db.log_event(a["id"], f"{a['name']} handed {len(created)} findings to QA as {qt['id']}")
