"""Read-only analytics. The dashboard, the reports, the daily email and the PM chat ALL use these
functions, so every surface shows the same numbers."""
import csv
import html
import io
from datetime import timedelta

from . import agents, config, db, timeutil

_PR_ORDER = "CASE priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END"


def _name(aid):
    return agents.agent_name(aid)


def _decorate(t):
    t = dict(t)
    t["agent_name"] = _name(t["agent_id"])
    t["turnaround_min"] = timeutil.minutes_between(t["created_at"], t["completed_at"])
    return t


# ---- tasks -------------------------------------------------------------------
def task_counts():
    rows = db.query("SELECT status, COUNT(*) n FROM tasks GROUP BY status")
    c = {s: 0 for s in agents.STATUSES}
    c.update({r["status"]: r["n"] for r in rows})
    c["total"] = sum(c[s] for s in agents.STATUSES)
    c["running"] = c["In Progress"]
    return c


def list_tasks(agent=None, status=None, priority=None, date=None, q=None, limit=500):
    where, args = [], []
    if agent:
        where.append("agent_id=?"); args.append(agent)
    if status:
        where.append("status=?"); args.append(status)
    if priority:
        where.append("priority=?"); args.append(priority)
    if date:
        s, e = timeutil.day_bounds(_d(date))
        where.append("created_at>=? AND created_at<?"); args += [s, e]
    if q:
        where.append("(title LIKE ? OR description LIKE ? OR id LIKE ?)"); args += [f"%{q}%"] * 3
    sql = "SELECT * FROM tasks" + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    return [_decorate(t) for t in db.query(sql, args + [limit])]


def _d(s):
    from datetime import date
    return date.fromisoformat(s)


def blocked_tasks():
    return [_decorate(t) for t in db.query("SELECT * FROM tasks WHERE status='Blocked' ORDER BY created_at DESC")]


# ---- employees ---------------------------------------------------------------
def agent_overview():
    s, e = timeutil.period_bounds("today")
    out = []
    for a in agents.AGENTS:
        cur = db.one("SELECT id,title,started_at FROM tasks WHERE agent_id=? AND status='In Progress' "
                     "ORDER BY started_at DESC LIMIT 1", (a["id"],))
        cnt = {r["status"]: r["n"] for r in db.query(
            "SELECT status, COUNT(*) n FROM tasks WHERE agent_id=? GROUP BY status", (a["id"],))}
        done_today = db.one("SELECT COUNT(*) n FROM tasks WHERE agent_id=? AND status='Completed' "
                            "AND completed_at>=? AND completed_at<?", (a["id"], s, e))["n"]
        finds_today = db.one("SELECT COUNT(*) n FROM findings WHERE agent_id=? AND created_at>=? AND created_at<?",
                             (a["id"], s, e))["n"]
        out.append({"id": a["id"], "name": a["name"], "title": a["title"], "control": a["control"],
                    "responsibilities": a["responsibilities"], "status": "active" if cur else "idle",
                    "current_task": cur, "queued": cnt.get("Queued", 0), "blocked": cnt.get("Blocked", 0),
                    "completed_total": cnt.get("Completed", 0), "output_today": done_today,
                    "findings_today": finds_today})
    return out


def agent_reports(period="today"):
    s, e = timeutil.period_bounds(period)
    rows = []
    for a in agents.AGENTS:
        aid = a["id"]
        done = db.query("SELECT * FROM tasks WHERE agent_id=? AND status='Completed' AND completed_at>=? "
                        "AND completed_at<?", (aid, s, e))
        times = [m for m in (timeutil.minutes_between(t["created_at"], t["completed_at"]) for t in done) if m is not None]
        pending = db.one("SELECT COUNT(*) n FROM tasks WHERE agent_id=? AND status IN ('Queued','In Progress')", (aid,))["n"]
        blocked = db.one("SELECT COUNT(*) n FROM tasks WHERE agent_id=? AND status='Blocked'", (aid,))["n"]
        raised = db.query("SELECT qa_status FROM findings WHERE agent_id=? AND created_at>=? AND created_at<?", (aid, s, e))
        confirmed = sum(1 for f in raised if f["qa_status"] == "confirmed")
        rejected = sum(1 for f in raised if f["qa_status"] == "rejected")
        kpis = [{"label": "Tasks completed", "value": len(done)}]
        if aid in agents.AUDITORS:
            kpis += [{"label": "Findings raised", "value": len(raised)},
                     {"label": "QA-confirmed", "value": f"{confirmed}/{confirmed + rejected}" if confirmed + rejected else "n/a"}]
        elif aid == "qa":
            reviewed = db.one("SELECT COUNT(*) n FROM findings WHERE qa_status!='pending'")["n"]
            fp = db.one("SELECT COUNT(*) n FROM findings WHERE qa_status='rejected'")["n"]
            kpis += [{"label": "Findings reviewed (all time)", "value": reviewed}, {"label": "False positives caught", "value": fp}]
        elif aid == "pm":
            routed = db.one("SELECT COUNT(*) n FROM tasks WHERE assigned_by=? AND source='pm' AND created_at>=? "
                            "AND created_at<?", (a["name"], s, e))["n"]
            kpis.append({"label": "Sub-tasks routed", "value": routed})
        rows.append({"id": aid, "name": a["name"], "title": a["title"], "completed": len(done), "pending": pending,
                     "blocked": blocked, "avg_turnaround_min": round(sum(times) / len(times), 1) if times else None,
                     "kpis": kpis})
    return rows


def top_performer(period="week"):
    s, e = timeutil.period_bounds(period)
    rows = db.query("SELECT agent_id, COUNT(*) n FROM tasks WHERE status='Completed' AND completed_at>=? "
                    "AND completed_at<? GROUP BY agent_id ORDER BY n DESC", (s, e))
    board = [{"agent": _name(r["agent_id"]), "completed": r["n"]} for r in rows]
    tied = [b for b in board if board and b["completed"] == board[0]["completed"]]
    return {"period": period, "leaderboard": board, "top": tied}


# ---- findings ----------------------------------------------------------------
def framework(control):
    c = (control or "").upper()
    for key, label in (("SOC", "SOC 2"), ("ISO", "ISO 27001"), ("GDPR", "GDPR")):
        if c.startswith(key):
            return label
    return "Other"


def findings_list(severity=None, status=None, period=None, limit=500):
    where, args = ["qa_status!='rejected'"], []
    if severity:
        where.append("severity=?"); args.append(severity.upper())
    if status:
        where.append("status=?"); args.append(status.upper())
    if period:
        s, e = timeutil.period_bounds(period)
        where.append("created_at>=? AND created_at<?"); args += [s, e]
    rows = db.query(f"SELECT * FROM findings WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?", args + [limit])
    for r in rows:
        r["agent_name"] = _name(r["agent_id"]); r["framework"] = framework(r["control"])
    return rows


def findings_list_for(task_id):
    rows = db.query("SELECT * FROM findings WHERE task_id=? ORDER BY id", (task_id,))
    for r in rows:
        r["agent_name"] = _name(r["agent_id"]); r["framework"] = framework(r["control"])
    return rows


def findings_summary(period="today"):
    rows = findings_list(period=period)
    sev = {k: 0 for k in agents.SEVERITIES}
    by_agent = {}
    for r in rows:
        sev[r["severity"]] = sev.get(r["severity"], 0) + 1
        by_agent[r["agent_name"]] = by_agent.get(r["agent_name"], 0) + 1
    return {"period": period, "total": len(rows), "by_severity": sev, "by_agent": by_agent, "details": rows}


def readiness():
    openf = db.query("SELECT severity FROM findings WHERE status='OPEN' AND qa_status!='rejected'")
    w = {"CRITICAL": 15, "MEDIUM": 5, "LOW": 1}
    return max(0, 100 - sum(w.get(f["severity"], 1) for f in openf))


# ---- agency report -------------------------------------------------------------
def agency_report(period="today"):
    s, e = timeutil.period_bounds(period)
    created = db.one("SELECT COUNT(*) n FROM tasks WHERE created_at>=? AND created_at<?", (s, e))["n"]
    done = db.query("SELECT * FROM tasks WHERE status='Completed' AND completed_at>=? AND completed_at<?", (s, e))
    times = [m for m in (timeutil.minutes_between(t["created_at"], t["completed_at"]) for t in done) if m is not None]
    allf = db.query("SELECT control, severity, status FROM findings WHERE qa_status!='rejected'")
    fw = {}
    for f in allf:
        fw[framework(f["control"])] = fw.get(framework(f["control"]), 0) + 1
    today = timeutil.local_today()
    trend = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        ds, de = timeutil.day_bounds(d)
        trend.append({"date": d.isoformat(),
                      "completed": db.one("SELECT COUNT(*) n FROM tasks WHERE status='Completed' AND completed_at>=? AND completed_at<?", (ds, de))["n"],
                      "findings": db.one("SELECT COUNT(*) n FROM findings WHERE qa_status!='rejected' AND created_at>=? AND created_at<?", (ds, de))["n"]})
    fs = findings_summary(period)
    open_by = {k: 0 for k in agents.SEVERITIES}
    for f in allf:
        if f["status"] == "OPEN":
            open_by[f["severity"]] = open_by.get(f["severity"], 0) + 1
    return {"period": period, "from": s, "to": e, "tasks_created": created, "tasks_completed": len(done),
            "avg_turnaround_min": round(sum(times) / len(times), 1) if times else None,
            "current": task_counts(), "findings_period": fs["total"], "findings_by_severity": fs["by_severity"],
            "open_findings_by_severity": open_by, "framework_distribution": fw, "readiness": readiness(),
            "trend": trend, "agents": agent_reports(period)}


# ---- daily email ----------------------------------------------------------------
def daily_email(period="today"):
    rep = agency_report(period)
    today = timeutil.local_today().strftime("%A %d %B %Y")
    s, e = timeutil.period_bounds(period)
    completed = [_decorate(t) for t in db.query("SELECT * FROM tasks WHERE status='Completed' AND completed_at>=? AND completed_at<? ORDER BY completed_at", (s, e))]
    running = [_decorate(t) for t in db.query("SELECT * FROM tasks WHERE status IN ('In Progress','Queued') ORDER BY status DESC, created_at")]
    blocked = blocked_tasks()
    c = rep["current"]
    esc = html.escape

    def table(head, rows):
        if not rows:
            return "<p style='color:#64748b'>None.</p>"
        th = "".join(f"<th style='text-align:left;padding:6px 10px;background:#0f172a;color:#e2e8f0'>{esc(h)}</th>" for h in head)
        tr = "".join("<tr>" + "".join(f"<td style='padding:6px 10px;border-bottom:1px solid #e2e8f0'>{esc(str(x))}</td>" for x in r) + "</tr>" for r in rows)
        return f"<table style='border-collapse:collapse;width:100%;font-size:13px'><tr>{th}</tr>{tr}</table>"

    kp = [[a["name"], a["completed"], a["pending"], a["blocked"],
           a["avg_turnaround_min"] if a["avg_turnaround_min"] is not None else "-",
           "; ".join(f"{k['label']}: {k['value']}" for k in a["kpis"][1:]) or "-"] for a in rep["agents"]]
    subject = f"CyberComply daily status - {timeutil.local_today().isoformat()}"
    ob = rep["open_findings_by_severity"]
    body = f"""<div style="font-family:Arial,sans-serif;max-width:760px;color:#0f172a">
<h2 style="margin:0">CyberComply daily status</h2><p style="color:#64748b;margin:2px 0 14px">{esc(today)}</p>
<p><b>Completed today:</b> {rep['tasks_completed']} &nbsp; <b>In progress:</b> {c['In Progress']} &nbsp;
<b>Queued:</b> {c['Queued']} &nbsp; <b>Blocked:</b> {c['Blocked']} &nbsp; <b>Audit readiness:</b> {rep['readiness']}%</p>
<p><b>Open findings:</b> Critical {ob['CRITICAL']}, Medium {ob['MEDIUM']}, Low {ob['LOW']}</p>
<h3>Completed today</h3>{table(['ID','Employee','Task','Turnaround (min)'], [[t['id'], t['agent_name'], t['title'], t['turnaround_min']] for t in completed])}
<h3>In progress / queued</h3>{table(['ID','Employee','Task','Status','Priority'], [[t['id'], t['agent_name'], t['title'], t['status'], t['priority']] for t in running])}
<h3>Blocked</h3>{table(['ID','Employee','Task','Reason'], [[t['id'], t['agent_name'], t['title'], t['blocked_reason']] for t in blocked])}
<h3>KPIs per employee (today)</h3>{table(['Employee','Completed','Pending','Blocked','Avg turnaround (min)','KPIs'], kp)}
<p style="color:#64748b;font-size:12px;margin-top:16px">Open the dashboard: {esc(config.PUBLIC_URL)}</p></div>"""
    text = "\n".join([subject, f"Completed today: {rep['tasks_completed']} | In progress: {c['In Progress']} | Queued: {c['Queued']} | Blocked: {c['Blocked']}"]
                     + [f"BLOCKED {t['id']} {t['agent_name']}: {t['blocked_reason']}" for t in blocked]
                     + [f"{r[0]}: completed {r[1]}, pending {r[2]}, blocked {r[3]}" for r in kp])
    return subject, body, text


# ---- CSV ------------------------------------------------------------------------------
def _csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def tasks_csv(**filters):
    ts = list_tasks(**filters)
    return _csv(["Task ID", "Created", "Assigned By", "Employee", "Title", "Description", "Priority", "Status",
                 "Deadline", "Started", "Completed", "Turnaround (min)", "Blocked reason", "Summary"],
                [[t["id"], t["created_at"], t["assigned_by"], t["agent_name"], t["title"], t["description"],
                  t["priority"], t["status"], t["deadline"], t["started_at"], t["completed_at"],
                  t["turnaround_min"], t["blocked_reason"], t["summary"]] for t in ts])


def findings_csv():
    fs = findings_list()
    return _csv(["Finding ID", "Task ID", "Employee", "Control", "Severity", "Status", "QA", "Description",
                 "Recommendation", "Created"],
                [[f["id"], f["task_id"], f["agent_name"], f["control"], f["severity"], f["status"], f["qa_status"],
                  f["description"], f["recommendation"], f["created_at"]] for f in fs])


def agents_csv(period="today"):
    rs = agent_reports(period)
    return _csv(["Employee", "Role", "Completed", "Pending", "Blocked", "Avg turnaround (min)", "KPIs"],
                [[r["name"], r["title"], r["completed"], r["pending"], r["blocked"], r["avg_turnaround_min"],
                  "; ".join(f"{k['label']}: {k['value']}" for k in r["kpis"])] for r in rs])
