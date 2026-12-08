#!/usr/bin/env python3
"""Regenerate .installed.json from cybercomply/agents.py so the two never drift apart."""
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from cybercomply import agents  # noqa: E402

doc = {
    "agency": {"name": "CyberComply", "type": "AI Compliance Audit Agency (SOC 2, ISO 27001, GDPR)",
               "client": "Startups and SMEs preparing for compliance audits",
               "services": ["Access review", "Cloud configuration review", "Vendor / GDPR assessment",
                            "Code and secrets review", "Policy drafting", "Audit evidence packs"]},
    "workflow": {"boss": "Assigns tasks via dashboard or chat",
                 "pm": "PM Orchestrator splits Boss requests into sub-tasks and tracks the ledger",
                 "handoff": "IAM, Cloud, Vendor and Code findings are automatically handed to QA Reviewer",
                 "qa": "QA Reviewer confirms findings or rejects them as false positives"},
    "integrations": {"ledger": "Google Sheet via Apps Script (apps_script/Code.gs)",
                     "email": "Daily bulletin via Apps Script time trigger",
                     "dashboard": "server.py + static/", "chat": "cybercomply/chat.py (tool-calling on live data)"},
    "employees": [{k: a[k] for k in ("id", "name", "title", "responsibilities", "inputs", "outputs", "tools", "kpis",
                                     "reports_to", "hands_to")} | {"system_prompt": a["prompt"]} for a in agents.AGENTS],
}
(root / ".installed.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
print("wrote .installed.json with", len(doc["employees"]), "employees")
