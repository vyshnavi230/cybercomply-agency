# CyberComply Agency - 23-Topic Presentation Outline & Demo Script

## Slide Deck Checklist (All 23 Required Topics)
1. **Problem Statement:** Manual GRC compliance audits are slow, fragmented, and error-prone.
2. **Objective:** Build a unified multi-agent compliance platform with role-based access.
3. **Goal:** Deliver end-to-end task routing, real-time Google Sheets ledger sync, and read-only audit verification.
4. **Dataset:** Structured compliance tasks, client requests, and security findings mapped to SOC 2 / ISO 27001 / GDPR.
5. **Technology Used:** Python, HTML/CSS/JS, LLM APIs (Gemini/Groq), Google Apps Script/Sheets, Docker, Render, GitHub.
6. **Architecture:** 3-role web frontend -> Python `server.py` -> AI worker + SQLite + Google Sheets bridge.
7. **Data Cleaning:** Normalized task statuses, filtered internal child tasks from Client My Requests, preserved Completed parent statuses.
8. **EDA Insights:** Audit readiness %, open findings by severity (Critical/Medium/Low), agent turnaround times.
9. **Modelling / Agent Logic:** Specialist AI agents (IAM Auditor, Cloud Inspector, Code Hunter, Vendor Evaluator, Policy Writer).
10. **Evaluation Results:** 5/5 automated `pytest` checks passed; live `/api/health` returns all services `true`.
11. **Dashboards:** Owner, Client (`user`), and Auditor portals.
12. **Application Flow:** Client Request -> Owner Triage -> AI Specialist Execution -> Google Sheets Sync -> Auditor Review.
13. **Local Installation Steps:** `setup.bat` / `run.bat` (Windows), `setup.sh` / `run.sh` (macOS/Linux), and `docker compose up --build`.
14. **Hosting:** Deployed on Render at `https://cybercomply-agency.onrender.com/` with automatic GitHub deploys.
15. **Testing:** Automated `pytest` suite + end-to-end manual verification across all 3 roles.
16. **SWOT:** Strengths (live sync, RBAC), Weaknesses (`localStorage` notes), Opportunities (ML classifier), Threats (API limits).
17. **Result / Output:** Working 3-role web app, live Google Sheet ledger, CSV/PDF reports, Auditor sign-off workflow.
18. **User Audience:** Security teams, compliance managers, SME founders, external auditors.
19. **Impact on Society:** Lowers compliance barriers for small organizations, improving data protection and security.
20. **Challenges:** Fixing `ReferenceError: eff` in Auditor Ledger, preventing child task status overrides, `pytest` collection conflict.
21. **Future Scope:** Server-side Auditor review persistence, SSO/OAuth, automated PDF evidence packs.
22. **Conclusion:** Fully functional, cloud-hosted, Docker-ready GRC platform meeting all PDS requirements.
23. **References:** SOC 2 Trust Services Criteria, ISO/IEC 27001, GDPR, Python/Render/Google Apps Script docs.

## Screen Recording Script (Upload to Google Drive: Anyone with link can view)
1. **Part 1 - Slides (2-3 min):** Walk through Problem, Architecture, Dashboards, Testing, SWOT, Conclusion.
2. **Part 2 - Clean Install (2 min):** Show extracting ZIP, running `setup.bat`, creating `.env` (hide real keys!), running `python -m pytest tests/test_app.py -v`, and starting `run.bat` / Docker.
3. **Part 3 - Live Demo (3-4 min):** Log in as **Owner** (assign task, check Client Requests & Reports), **Client (`user`)** (submit request, view My Requests), and **Auditor** (show Overview, Evidence Ledger, and save a Verified/Flagged note on Findings & Controls). Finish with a quick code walkthrough (`server.py`, `static/app.js`, `tests/test_app.py`).
