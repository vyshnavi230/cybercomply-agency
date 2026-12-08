"""A tiny stand-in for the Anthropic API, used ONLY by the automated tests (no API key needed)."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


def _text(t):
    return {"content": [{"type": "text", "text": t}], "stop_reason": "end_turn"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system = body.get("system", "")
        last = body["messages"][-1]
        user_text = last["content"] if isinstance(last["content"], str) else json.dumps(last["content"])
        if body.get("tools"):                                   # chat mode
            if isinstance(last["content"], list) and last["content"][0].get("type") == "tool_result":
                out = _text("Live data says: " + last["content"][0]["content"])
            else:
                low = user_text.lower()
                if "blocked" in low:
                    tool = ("list_blocked_tasks", {})
                elif "assign" in low:
                    tool = ("create_task", {"agent": "policy", "title": "Write 3 policies", "priority": "High"})
                else:
                    tool = ("get_task_counts", {})
                out = {"content": [{"type": "tool_use", "id": "tu_1", "name": tool[0], "input": tool[1]}],
                       "stop_reason": "tool_use"}
        else:                                                   # agent work mode
            out = _text(json.dumps(self.agent_result(system, user_text)))
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def agent_result(self, system, user):
        if "NEEDS_INPUT" in user:
            return {"summary": "Cannot proceed", "deliverable": "", "findings": [],
                    "blocked": {"reason": "No evidence supplied: need the user export"}}
        if "PM Orchestrator" in system:
            return {"summary": "Split into 2 sub-tasks", "deliverable": "# Plan\n1. IAM review\n2. Policy draft",
                    "findings": [], "blocked": None,
                    "subtasks": [{"agent": "iam", "title": "Review access list", "description": "Review: admin without MFA", "priority": "High"},
                                 {"agent": "policy", "title": "Draft access policy", "description": "Draft policy", "priority": "Medium"}]}
        if "QA Reviewer" in system:
            ids = re.findall(r"F-\d+", user.split("ORIGINAL DELIVERABLE")[0])
            return {"summary": f"Reviewed {len(ids)} findings", "deliverable": "# QA verdicts", "findings": [], "blocked": None,
                    "verdicts": [{"finding_id": i, "verdict": "confirmed" if n == 0 else "rejected", "reason": "mock verdict"}
                                 for n, i in enumerate(ids)]}
        if any(k in system for k in ("IAM Auditor", "Cloud Inspector", "Vendor Evaluator", "Code Hunter")):
            return {"summary": "Two issues found", "deliverable": "# Review\nDetails...", "blocked": None,
                    "findings": [{"control": "SOC 2 CC6.1", "severity": "CRITICAL", "description": "Admin account without MFA", "recommendation": "Enforce MFA"},
                                 {"control": "ISO 27001 A.9", "severity": "LOW", "description": "Stale account", "recommendation": "Disable it"}]}
        return {"summary": "Deliverable ready", "deliverable": "# Document\nContent", "findings": [], "blocked": None}


def start():
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"
