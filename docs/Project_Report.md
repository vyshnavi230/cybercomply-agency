# CyberComply Agency - Project Report & Technical Documentation

**Author:** Vyshnavi Prakash | **Live URL:** https://cybercomply-agency.onrender.com/ | **GitHub:** https://github.com/vyshnavi230/cybercomply-agency

## 1. Product Requirements Document (PRD)
- **Overview:** Autonomous multi-agent GRC (Governance, Risk, and Compliance) web application mapped to SOC 2, ISO 27001, and GDPR.
- **Goals & Objectives:** Automate compliance task routing, evidence collection, finding logging, and audit readiness reporting with tamper-resistant role separation.
- **Personas:**
  1. *Owner / Admin:* Assigns specialist AI agent tasks, triages client requests, manages integrations, exports reports.
  2. *Client / User:* Submits compliance/security requests and tracks live status and outputs.
  3. *Auditor:* Reviews read-only Evidence Ledger and records independent Verified/Flagged sign-off notes on Findings.
- **Functional Requirements:** Role-based login, task creation & assignment, client request routing, automated LLM agent execution, findings & controls review, Google Sheets ledger sync, CSV/PDF export.
- **Non-Functional Requirements:** Security (no hardcoded secrets, read-only auditor integrity), availability (cloud-hosted on Render), reproducibility (Docker + pinned setup scripts), usability (responsive web UI).
- **MoSCoW Prioritization:**
  - *Must Have:* 3-role dashboards, Google Sheets sync, task/finding ledger, setup scripts, pytest suite.
  - *Should Have:* Auditor Review sign-off notes, email reporting bridge, CSV/PDF exports.
  - *Could Have:* Mobile app wrapper, SSO/OAuth login, database-persisted auditor review log.
  - *Won't Have (v1):* Direct editing or deletion of raw evidence rows by Auditor.

## 2. Technical Requirements Document (TRD)
- **Backend:** Python 3.11+ (`server.py` + `cybercomply/` modules: `agents`, `auth`, `chat`, `config`, `db`, `queries`, `sheets`, `worker`).
- **Frontend:** Vanilla HTML/CSS/JavaScript (`static/app.js`) with live polling, Chart.js visualizations, and `localStorage` persistence for Auditor sign-off notes.
- **AI / LLM Stack:** Gemini / Groq LLM APIs for multi-agent GRC task execution and chat queries.
- **Database & Sync:** SQLite local ledger + real-time Google Apps Script webhook bridge to Google Sheets (`Ledger`, `Findings`, `Overview`).
- **Deployment:** GitHub -> Render (HTTPS), plus local `Dockerfile`, `docker-compose.yml`, `setup.bat`/`setup.sh`, `run.bat`/`run.sh`.

## 3. Data Science & Analytics Design
- **Data Sources:** Structured compliance tasks, client request tickets, specialist agent outputs, and security findings mapped to SOC 2 (CC6.1, CC6.6, CC7.2) and ISO 27001 (A.9, A.12, A.18).
- **KPIs & Evaluation:** Audit Readiness %, Open Critical/Medium/Low Findings, Tasks Completed vs. Pending/Blocked, Average Turnaround Time (minutes), Framework Distribution.
- **Explainability & Reproducibility:** Every finding links back to its source task ID (`T-xxxx`), assigned specialist agent, QA status, control mapping, and remediation fix.
- **Data Ethics & GDPR:** No real customer PII stored; environment variables isolated in `.env`; `.env.example` contains placeholders only; Auditor role restricted to read-only evidence access.

## 4. System Architecture & Diagrams (Mermaid)
```mermaid
flowchart LR
  Owner[Owner Dashboard] --> API[Python server.py]
  Client[Client Portal] --> API
  Auditor[Auditor Portal - Read-Only] --> API
  API --> DB[(SQLite Ledger)]
  API --> Agents[AI Specialist Agents / LLM APIs]
  API --> Sheets[Google Apps Script -> Google Sheets]
  API --> Email[Email Bridge]
```

### Request-to-Audit Sequence
```mermaid
sequenceDiagram
  participant C as Client (user)
  participant O as Owner
  participant A as AI Agent Worker
  participant S as Google Sheets
  participant Au as Auditor
  C->>O: Submit [CLIENT REQUEST]
  O->>A: Assign specialist task
  A->>S: Sync status & findings
  Au->>S: Read-only Ledger review
  Au->>Au: Mark Verified / Flagged + Note
```

## 5. Testing & Verification
- **Automated Tests (`pytest`):** `python -m pytest tests/test_app.py -v` -> **5 passed in 0.05s**.
  - `test_required_project_files_exist` (PASSED)
  - `test_no_hardcoded_secrets_in_env_example` (PASSED)
  - `test_frontend_has_all_three_role_views` (PASSED)
  - `test_auditor_ledger_has_no_eff_reference_error` (PASSED)
  - `test_client_request_completed_status_preserved` (PASSED)
- **Live Health Check:** `GET /api/health` -> `{"ok": true, "llm": true, "sheets": true, "worker": true}`.

## 6. SWOT Analysis & Future Scope
- **Strengths:** Real multi-role GRC workflow, live Google Sheets sync, tamper-resistant Auditor design, cloud + Docker deployment.
- **Weaknesses:** Auditor review notes currently stored in browser `localStorage` rather than server-side DB.
- **Opportunities:** Add ML-based risk severity classifier, SSO login, and Slack/Jira alerts.
- **Threats:** LLM API rate limits or external webhook latency.
- **Future Scope:** Persist Auditor sign-offs to SQLite/Google Sheets, add automated PDF evidence bundles, expand ISO 27001/GDPR control templates.

## 7. Declaration of Original Work & AI Tool Usage
I declare that CyberComply Agency is my original project submission. I have tested, verified, and understand the architecture, code, integrations, and results. AI tools (Gemini) were used as a development assistant for debugging, refactoring suggestions, test scaffolding, and documentation formatting.
