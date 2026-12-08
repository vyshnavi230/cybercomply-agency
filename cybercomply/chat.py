"""Chat with the PM (or any employee). Answers come from tool calls on the real database.
If the LLM is unavailable a rule-based fallback answers the core questions from the same data."""
import json
import re
from datetime import date, timedelta

from . import agents, auth, db, llm, queries, timeutil

TOOLS = [
    {"name": "get_task_counts", "description": "Counts of tasks by status (Queued, In Progress, Blocked, Completed) and total.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "list_tasks", "description": "List tasks with optional filters. agent is an employee id (pm, iam, cloud, vendor, code, qa, policy, evidence).",
     "input_schema": {"type": "object", "properties": {
         "agent": {"type": "string"}, "status": {"type": "string", "enum": agents.STATUSES},
         "priority": {"type": "string", "enum": agents.PRIORITIES}, "date": {"type": "string", "description": "YYYY-MM-DD created date"},
         "limit": {"type": "integer"}}}},
    {"name": "list_blocked_tasks", "description": "All blocked tasks with the reason each is blocked.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_agent_status", "description": "One employee's status: active/idle, current task, queue, output today.",
     "input_schema": {"type": "object", "properties": {"agent": {"type": "string"}}, "required": ["agent"]}},
    {"name": "get_findings_summary", "description": "Compliance findings raised in a period, by severity and by employee, with details.",
     "input_schema": {"type": "object", "properties": {"period": {"type": "string", "enum": ["today", "week"]}}}},
    {"name": "get_top_performer", "description": "Leaderboard of tasks completed per employee.",
     "input_schema": {"type": "object", "properties": {"period": {"type": "string", "enum": ["today", "week"]}}}},
    {"name": "create_task", "description": "Create and assign a new task to an employee.",
     "input_schema": {"type": "object", "properties": {
         "agent": {"type": "string"}, "title": {"type": "string"}, "description": {"type": "string"},
         "priority": {"type": "string", "enum": agents.PRIORITIES}, "deadline": {"type": "string", "description": "YYYY-MM-DD"}},
         "required": ["agent", "title"]}},
]


def _slim(t):
    return {k: t.get(k) for k in ("id", "agent_name", "title", "priority", "status", "deadline", "created_at",
                                  "completed_at", "blocked_reason", "assigned_by")}


def run_tool(name, args, who, can_assign):
    args = args or {}
    if name == "get_task_counts":
        return queries.task_counts()
    if name == "list_tasks":
        agent = agents.resolve_agent(args["agent"]) if args.get("agent") else None
        ts = queries.list_tasks(agent=agent, status=args.get("status"), priority=args.get("priority"),
                                date=args.get("date"), limit=min(int(args.get("limit") or 30), 60))
        return {"count": len(ts), "tasks": [_slim(t) for t in ts]}
    if name == "list_blocked_tasks":
        return [_slim(t) for t in queries.blocked_tasks()]
    if name == "get_agent_status":
        aid = agents.resolve_agent(args.get("agent"))
        return next((o for o in queries.agent_overview() if o["id"] == aid), {"error": "unknown employee"})
    if name == "get_findings_summary":
        s = queries.findings_summary(args.get("period") or "today")
        s["details"] = [{k: f[k] for k in ("id", "severity", "control", "description", "agent_name", "status")} for f in s["details"][:25]]
        return s
    if name == "get_top_performer":
        return queries.top_performer(args.get("period") or "week")
    if name == "create_task":
        if not can_assign:
            return {"error": "This account is read-only and cannot create tasks."}
        return create_task(args, who)
    return {"error": f"unknown tool {name}"}


def create_task(args, who):
    aid = agents.resolve_agent(args.get("agent"))
    if not aid:
        return {"error": f"unknown employee '{args.get('agent')}'. Valid: " + ", ".join(a["name"] for a in agents.AGENTS)}
    title = (args.get("title") or "").strip()[:140]
    if not title:
        return {"error": "a title is required"}
    pr = args.get("priority") if args.get("priority") in agents.PRIORITIES else "Medium"
    dl = args.get("deadline")
    try:
        if dl:
            date.fromisoformat(dl)
    except ValueError:
        return {"error": "deadline must be YYYY-MM-DD"}
    t = db.create_task(aid, title, args.get("description") or title, pr, assigned_by=who, deadline=dl or None, source="chat")
    db.log_event(aid, f"{who} assigned {t['id']} to {agents.agent_name(aid)} via chat")
    return {"created": True, "id": t["id"], "agent": agents.agent_name(aid), "title": t["title"],
            "priority": t["priority"], "deadline": t["deadline"], "status": t["status"]}


def _system(thread, can_assign):
    today = timeutil.local_today()
    base = (f"Today is {today.strftime('%A')} {today.isoformat()}. You talk to the Boss of CyberComply, an AI "
            "compliance-audit agency with 8 employees. ANSWER ONLY FROM TOOL RESULTS. Call the tools for every "
            "factual question about tasks, findings, employees or performance; never guess or reuse numbers from "
            "memory. If a tool returns nothing, say so plainly. Be concise, list task ids, and give details when asked. "
            "Resolve relative dates ('tomorrow') to YYYY-MM-DD before calling create_task, and confirm the new task id.")
    if thread == "pm":
        return "You are the PM Orchestrator (Chief of Staff). " + base
    a = agents.BY_ID[thread]
    return (f"You are {a['name']}, {a['title']}. Role: {a['responsibilities']} Answer questions about your own work "
            f"(use get_agent_status with agent='{thread}' and list_tasks). You cannot create tasks; suggest the Boss "
            "assign them via the PM. " + base)


def reply(thread, text, user):
    can_assign = auth.can(user, "assign") and thread == "pm"
    who = user["display"]
    if llm.available():
        try:
            return _llm_reply(thread, text, who, can_assign)
        except llm.LLMError as e:
            return _fallback(text, who, can_assign, thread) + f"\n\n_(LLM unavailable, answered by built-in rules from the same data: {str(e)[:120]})_"
    return _fallback(text, who, can_assign, thread) + "\n\n_(No LLM key configured. Answered by built-in rules from the same data.)_"


def _llm_reply(thread, text, who, can_assign):
    hist = db.chat_history(thread, 12)
    msgs = [{"role": m["role"], "content": m["content"]} for m in hist]
    if not msgs or msgs[-1]["content"] != text:
        msgs.append({"role": "user", "content": text})
    # the API requires alternating roles starting with user
    cleaned = []
    for m in msgs:
        if cleaned and cleaned[-1]["role"] == m["role"]:
            cleaned[-1]["content"] += "\n" + m["content"]
        else:
            cleaned.append(dict(m))
    while cleaned and cleaned[0]["role"] != "user":
        cleaned.pop(0)
    tools = [t for t in TOOLS if can_assign or t["name"] != "create_task"]
    for _ in range(6):
        resp = llm.messages(_system(thread, can_assign), cleaned, tools=tools, max_tokens=1500)
        uses = [b for b in resp.get("content", []) if b.get("type") == "tool_use"]
        if not uses:
            return llm.text_of(resp) or "I could not produce an answer."
        cleaned.append({"role": "assistant", "content": resp["content"]})
        results = []
        for u in uses:
            try:
                out = run_tool(u["name"], u.get("input"), who, can_assign)
            except Exception as e:
                out = {"error": str(e)}
            results.append({"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(out, default=str)[:7000]})
        cleaned.append({"role": "user", "content": results})
    return "I needed too many lookups to answer that. Please ask a narrower question."


# ---- rule-based fallback ---------------------------------------------------------------------
def _due(word):
    today = timeutil.local_today()
    w = (word or "").lower()
    if "tomorrow" in w:
        return (today + timedelta(days=1)).isoformat()
    if "today" in w:
        return today.isoformat()
    m = re.search(r"\d{4}-\d{2}-\d{2}", w)
    return m.group(0) if m else None


def _fmt_tasks(ts):
    return "\n".join(f"- {t['id']} · {t['agent_name']} · {t['title']} ({t['priority']})" for t in ts) or "- none"


def _fallback(text, who, can_assign, thread="pm"):
    t = text.lower()
    m = re.search(r"assign (?:a )?(?:new )?task to (?:the )?(.+?)\s*:\s*(.+)", text, re.I | re.S)
    if m:
        if not can_assign:
            return "This account or chat cannot create tasks."
        rest = m.group(2).strip()
        r = create_task({"agent": m.group(1), "title": re.sub(r",?\s*due\s+\S+.*$", "", rest, flags=re.I)[:140],
                         "description": rest, "deadline": _due(rest)}, who)
        if r.get("error"):
            return r["error"]
        return (f"Created **{r['id']}** for {r['agent']}: {r['title']} (priority {r['priority']}, "
                f"due {r['deadline'] or 'no deadline'}). It is Queued and logged in the ledger.")
    if "blocked" in t:
        bs = queries.blocked_tasks()
        return "Blocked tasks:\n" + ("\n".join(f"- {b['id']} · {b['agent_name']} · {b['title']}: {b['blocked_reason']}" for b in bs) or "- none, nothing is blocked.")
    if "most tasks" in t or "top performer" in t or "completed the most" in t:
        tp = queries.top_performer("week")
        if not tp["top"]:
            return "No tasks have been completed this week yet."
        board = ", ".join(f"{b['agent']} {b['completed']}" for b in tp["leaderboard"])
        return f"This week **{' and '.join(b['agent'] for b in tp['top'])}** completed the most tasks ({tp['top'][0]['completed']}). Leaderboard: {board}."
    if "finding" in t or "lead" in t or "sales" in t or "post" in t or "audit team" in t or "status of the" in t:
        period = "week" if "week" in t else "today"
        fs = queries.findings_summary(period)
        sv = fs["by_severity"]
        lines = [f"Findings logged {period}: **{fs['total']}** (Critical {sv['CRITICAL']}, Medium {sv['MEDIUM']}, Low {sv['LOW']})."]
        lines += [f"- {f['id']} [{f['severity']}] {f['control']} · {f['agent_name']}: {f['description']}" for f in fs["details"][:15]]
        ov = [o for o in queries.agent_overview() if o["id"] in agents.AUDITORS]
        lines.append("Audit team: " + "; ".join(f"{o['name']} {o['status']} (output today {o['output_today']})" for o in ov))
        return "\n".join(lines)
    for a in agents.AGENTS:
        if a["name"].lower() in t or (a["id"] in re.findall(r"\w+", t) and len(a["id"]) > 2):
            o = next(x for x in queries.agent_overview() if x["id"] == a["id"])
            cur = f"working on {o['current_task']['id']} ({o['current_task']['title']})" if o["current_task"] else "idle"
            return (f"**{o['name']}** is {o['status']}, {cur}. Queued: {o['queued']}, blocked: {o['blocked']}, "
                    f"completed today: {o['output_today']}, findings today: {o['findings_today']}.")
    if thread != "pm":                      # inside an employee's own chat, "you/your" means that employee
        a = agents.BY_ID[thread]
        o = next(x for x in queries.agent_overview() if x["id"] == a["id"])
        cur = f"working on {o['current_task']['id']} ({o['current_task']['title']})" if o["current_task"] else "idle"
        mine = queries.list_tasks(agent=a["id"], limit=5)
        return (f"I'm **{o['name']}** and I'm {o['status']}, {cur}. Queued: {o['queued']}, blocked: {o['blocked']}, "
                f"completed today: {o['output_today']}, findings raised today: {o['findings_today']}.\nMy latest tasks:\n{_fmt_tasks(mine)}")
    if "how many" in t and ("task" in t or "project" in t or "running" in t):
        c = queries.task_counts()
        running = queries.list_tasks(status="In Progress")
        return (f"**{c['In Progress']}** running now, {c['Queued']} queued, {c['Blocked']} blocked, "
                f"{c['Completed']} completed ({c['total']} total).\nRunning:\n{_fmt_tasks(running)}")
    c = queries.task_counts()
    return (f"I can answer from the live ledger: running tasks, blocked tasks, findings today, top performer, "
            f"employee status, and create tasks ('assign a task to the Policy Writer: ...'). Right now there are "
            f"{c['total']} tasks ({c['In Progress']} running, {c['Blocked']} blocked).")
