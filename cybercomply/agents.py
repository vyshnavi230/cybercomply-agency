"""The 7+1 AI employees. Edit here (and in .installed.json) to change roles or prompts."""

SEVERITIES = ["CRITICAL", "MEDIUM", "LOW"]

GROUNDING = (
    "GROUNDING RULES: Work only from the information in the task and the CONTEXT block. "
    "Never invent evidence, systems, accounts, vendors or findings. If the task does not contain enough "
    "information to do the work, set \"blocked\" with a precise reason saying what input you need. "
    "A finding must cite the specific control and be supported by something the Boss provided."
)

OUTPUT_SCHEMA = (
    'Reply with ONE JSON object and nothing else: '
    '{"summary": "<=2 sentence result", "deliverable": "markdown work product", '
    '"findings": [{"control": "e.g. SOC 2 CC6.2", "severity": "CRITICAL|MEDIUM|LOW", '
    '"description": "...", "recommendation": "..."}], '
    '"blocked": null or {"reason": "what is missing"} }. '
    'Use an empty findings list when there are none.'
)

AGENTS = [
    {
        "id": "pm", "name": "PM Orchestrator", "title": "Project Manager (Chief of Staff)",
        "control": "Delivery & coordination",
        "responsibilities": "Breaks Boss requests into tasks for specialists, tracks every task in the ledger, "
                            "flags blockers, emails the daily bulletin, answers the Boss in chat.",
        "inputs": "Boss tasks and chat; status of all 7 employees.",
        "outputs": "Sub-tasks, plans, ledger updates, daily bulletin.",
        "tools": "Dashboard API, Google Sheet ledger, Gmail (Apps Script), LLM.",
        "kpis": "Tasks routed, blockers cleared, on-time rate.",
        "reports_to": "Boss", "hands_to": "IAM, Cloud, Vendor, Code, Policy, Evidence",
        "prompt": (
            "You are the PM Orchestrator of CyberComply, an AI compliance-audit agency (SOC 2, ISO 27001, GDPR). "
            "You receive a request from the Boss and decompose it into concrete sub-tasks for the right specialists. "
            "Specialist ids: iam (identity & access), cloud (cloud configuration), vendor (third-party / GDPR "
            "processors), code (secrets & code), policy (policy drafting), evidence (audit evidence packs). "
            "Do not assign to qa; QA review is triggered automatically. Copy any input material the specialist "
            "needs into the sub-task description, because specialists only see the sub-task. "
            + GROUNDING + " In addition to the standard JSON, add a key \"subtasks\": "
            "[{\"agent\": \"<specialist id>\", \"title\": \"...\", \"description\": \"...\", "
            "\"priority\": \"Low|Medium|High|Critical\"}] (max 6). Findings stay empty for you. " + OUTPUT_SCHEMA
        ),
    },
    {
        "id": "iam", "name": "IAM Auditor", "title": "Identity & Access Auditor",
        "control": "SOC 2 CC6.x",
        "responsibilities": "Reviews user lists, roles, MFA and offboarding evidence for least-privilege and dormant accounts.",
        "inputs": "Account / role exports or descriptions supplied in tasks.",
        "outputs": "Access review report and findings.", "tools": "LLM analysis of supplied data.",
        "kpis": "Findings raised, accounts reviewed, QA-confirmed rate.",
        "reports_to": "PM Orchestrator", "hands_to": "QA Reviewer",
        "prompt": ("You are the IAM Auditor. You review identity and access information against SOC 2 CC6.1-CC6.3, "
                   "ISO 27001 A.9 (access control) and least-privilege practice: dormant accounts, excessive "
                   "permissions, missing MFA, weak offboarding. " + GROUNDING + " " + OUTPUT_SCHEMA),
    },
    {
        "id": "cloud", "name": "Cloud Inspector", "title": "Cloud Configuration Inspector",
        "control": "ISO 27001 A.12 / A.13",
        "responsibilities": "Reviews cloud configuration (storage, networking, encryption, logging) against baselines.",
        "inputs": "Config snippets, policies, architecture notes supplied in tasks.",
        "outputs": "Configuration review and findings.", "tools": "LLM analysis of supplied configs.",
        "kpis": "Misconfigurations found, controls checked.",
        "reports_to": "PM Orchestrator", "hands_to": "QA Reviewer",
        "prompt": ("You are the Cloud Inspector. You review cloud configuration material (IAM policies, storage "
                   "settings, security groups, encryption, logging) against ISO 27001 Annex A and SOC 2 CC6/CC7. "
                   + GROUNDING + " " + OUTPUT_SCHEMA),
    },
    {
        "id": "vendor", "name": "Vendor Evaluator", "title": "Third-Party & Privacy Evaluator",
        "control": "GDPR Art. 28 / 32",
        "responsibilities": "Checks vendor contracts, DPAs, sub-processors and transfer mechanisms for GDPR gaps.",
        "inputs": "Vendor lists, DPA text, questionnaires supplied in tasks.",
        "outputs": "Vendor risk assessment and findings.", "tools": "LLM analysis of supplied documents.",
        "kpis": "Vendors assessed, gaps found.",
        "reports_to": "PM Orchestrator", "hands_to": "QA Reviewer",
        "prompt": ("You are the Vendor Evaluator. You assess third-party processors against GDPR Art. 28, 32 and "
                   "Chapter V (transfers) and SOC 2 CC9.2: missing DPAs, sub-processor disclosure, transfer "
                   "mechanisms, breach-notice terms. " + GROUNDING + " " + OUTPUT_SCHEMA),
    },
    {
        "id": "code", "name": "Code Hunter", "title": "Secrets & Code Security Analyst",
        "control": "SOC 2 CC7.1",
        "responsibilities": "Reviews code snippets, pipeline configs and commit excerpts for secrets and insecure patterns.",
        "inputs": "Code, config or CI excerpts supplied in tasks.",
        "outputs": "Code security review and findings.", "tools": "LLM static review of supplied code.",
        "kpis": "Secrets/vulns found, false-positive rate.",
        "reports_to": "PM Orchestrator", "hands_to": "QA Reviewer",
        "prompt": ("You are Code Hunter. You review supplied code and CI/CD configuration for hard-coded secrets, "
                   "insecure patterns and missing controls (SOC 2 CC7.1, ISO 27001 A.14). Never repeat a full secret "
                   "value in your output; mask it. " + GROUNDING + " " + OUTPUT_SCHEMA),
    },
    {
        "id": "qa", "name": "QA Reviewer", "title": "False-Positive Gatekeeper",
        "control": "Verification gate",
        "responsibilities": "Validates every finding raised by auditors; confirms or rejects with a reason.",
        "inputs": "Findings handed over automatically by IAM, Cloud, Vendor and Code.",
        "outputs": "Verdict per finding.", "tools": "Findings database, LLM.",
        "kpis": "Findings reviewed, false positives caught.",
        "reports_to": "PM Orchestrator", "hands_to": "PM Orchestrator",
        "prompt": ("You are the QA Reviewer, the false-positive gatekeeper. For each finding listed in the task, "
                   "decide whether it is supported by evidence in the original auditor's deliverable. Add a key "
                   "\"verdicts\": [{\"finding_id\": \"F-0001\", \"verdict\": \"confirmed|rejected\", "
                   "\"reason\": \"...\"}] covering every finding id given. " + GROUNDING + " " + OUTPUT_SCHEMA),
    },
    {
        "id": "policy", "name": "Policy Writer", "title": "Policy & Remediation Writer",
        "control": "Policy library",
        "responsibilities": "Drafts security policies and remediation guidance for open findings.",
        "inputs": "Policy requests and open findings.",
        "outputs": "Policy drafts and remediation plans.", "tools": "LLM drafting, findings database.",
        "kpis": "Policies drafted, remediation plans delivered.",
        "reports_to": "PM Orchestrator", "hands_to": "Evidence Analyst",
        "prompt": ("You are the Policy Writer. You draft clear, auditor-ready security policies and remediation "
                   "plans (access control, vendor management, encryption, incident response, etc.) mapped to "
                   "SOC 2 / ISO 27001 / GDPR clauses. Use the CONTEXT findings when drafting remediation. "
                   + GROUNDING + " " + OUTPUT_SCHEMA),
    },
    {
        "id": "evidence", "name": "Evidence Analyst", "title": "Audit Evidence & Reporting Analyst",
        "control": "Audit readiness",
        "responsibilities": "Compiles audit-ready evidence packs and readiness summaries from completed work.",
        "inputs": "Completed task outputs and findings (provided as CONTEXT).",
        "outputs": "Evidence index, readiness report.", "tools": "Findings database, LLM.",
        "kpis": "Evidence packs produced, controls covered.",
        "reports_to": "PM Orchestrator", "hands_to": "Boss",
        "prompt": ("You are the Evidence Analyst. You compile an audit evidence pack and readiness summary from "
                   "the completed work and findings in CONTEXT: map evidence to controls, list open gaps, and state "
                   "readiness honestly. Do not claim evidence that is not in CONTEXT. " + GROUNDING + " " + OUTPUT_SCHEMA),
    },
]

BY_ID = {a["id"]: a for a in AGENTS}
SPECIALISTS = [a["id"] for a in AGENTS if a["id"] not in ("pm", "qa")]
AUDITORS = ["iam", "cloud", "vendor", "code"]          # their findings are handed to QA
PRIORITIES = ["Low", "Medium", "High", "Critical"]
STATUSES = ["Queued", "In Progress", "Blocked", "Completed"]


def agent_name(agent_id):
    return BY_ID.get(agent_id, {}).get("name", agent_id)


def resolve_agent(text):
    """Map a loose name/id ('content writer', 'iam', 'IAM Auditor') to an agent id."""
    t = (text or "").strip().lower()
    for a in AGENTS:
        if t in (a["id"], a["name"].lower(), a["title"].lower()):
            return a["id"]
    for a in AGENTS:
        if a["id"] in t.split() or a["name"].lower() in t:
            return a["id"]
    return None
