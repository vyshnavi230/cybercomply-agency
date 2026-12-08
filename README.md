# CyberComply: an autonomous AI compliance-audit agency

Boss Command Center for a team of **8 AI employees** (1 Project Manager + 7 specialists) that review a
client's evidence against SOC 2, ISO 27001 and GDPR. The Boss assigns tasks from a hosted dashboard or by chatting
with the PM. Every task is logged to a Google Sheet ledger, and a daily status email is sent automatically.

**No third-party Python packages are needed** (standard library only, Python 3.10+).

## The team
| Employee | Role | Hands work to |
|---|---|---|
| PM Orchestrator | Splits Boss requests into sub-tasks, tracks the ledger, answers chat | Specialists |
| IAM Auditor | Access reviews (SOC 2 CC6) | QA Reviewer |
| Cloud Inspector | Cloud configuration (ISO 27001 A.12/A.13) | QA Reviewer |
| Vendor Evaluator | Third-party / GDPR Art. 28 | QA Reviewer |
| Code Hunter | Secrets and insecure code | QA Reviewer |
| QA Reviewer | Confirms findings or rejects false positives | PM |
| Policy Writer | Policies and remediation plans | Evidence Analyst |
| Evidence Analyst | Audit evidence packs | Boss |

Full role definitions (inputs, outputs, tools, KPIs) are in `cybercomply/agents.py` and `.installed.json`.

## Logins (three roles)
| Role | Default username | Permissions |
|---|---|---|
| Owner (the Boss) | `owner` | Everything: assign, re-queue, export, send email, sync Sheet |
| User | `user` | View, assign tasks, chat |
| Auditor | `auditor` | Read-only: view and export; chat cannot create tasks |

Passwords come from `OWNER_PASSWORD`, `USER_PASSWORD`, `AUDITOR_PASSWORD`. If one is unset a random password is
printed in the server log at startup.

---
## Step 1. Run it on your computer
```bash
cp .env.example .env          # Windows: copy .env.example .env
# edit .env: set the three passwords and ANTHROPIC_API_KEY
python server.py              # Windows: py server.py
```
Open http://localhost:8000 and sign in as `owner`.

## Step 2. Run the automated tests (no API key needed)
```bash
python tests/test_end_to_end.py
```
Expect `31 passed, 0 failed`. This proves login roles, the task workflow, QA hand-off, blocked tasks, reports,
CSV export and chat answers, using a mock AI.

## Step 3. Load realistic test data (needs your API key)
With the server running:
```bash
python scripts/seed_test_data.py --password "YOUR_OWNER_PASSWORD" --wait --ask
```
This sends 8 fictional "Acme Test Ltd" scenarios through the real API, waits while the AI employees process them,
prints the findings, and asks the PM the assignment's example questions. Save this terminal output as evidence.

## Step 4. Connect the Google Sheet and the daily email
1. Create a new Google Sheet named `CyberComply Ledger`.
2. **Extensions > Apps Script.** Delete the sample code and paste all of `apps_script/Code.gs`.
3. Edit `CONFIG` at the top: choose long random strings for `SECRET` and `REPORT_TOKEN`, set `EMAIL_TO` to your
   inbox. Leave `SERVER_URL` until you have deployed (Step 6), then come back and set it.
4. **Deploy > New deployment > Web app.** Execute as **Me**, access **Anyone**. Authorize when asked
   (click Advanced > Go to project if Google warns you). Copy the **Web app URL**.
5. Put these in `.env` (and later in Render): `SHEETS_WEBHOOK_URL` = the Web app URL, `SHEETS_SECRET` = your
   `SECRET`, `REPORT_TOKEN` = your `REPORT_TOKEN`. Restart the server.
6. In the dashboard open **Reports > Integrations** and press **Sync all to Sheet now**. The `Ledger` and
   `Findings` tabs appear. The top bar should say "Google Sheet: in sync".
7. In the Apps Script editor choose `installDailyTrigger` and press **Run** once. This schedules the daily email.
   To test straight away, run `sendDailyReport`, or press **Email today's report now** in the dashboard.
8. Share the Sheet (**Share > Anyone with the link > Viewer**) for your submission.

## Step 5. Put the code on GitHub
```bash
git init && git add . && git commit -m "CyberComply agency"
git branch -M main
git remote add origin https://github.com/YOUR_NAME/cybercomply-agency.git
git push -u origin main
```
`.env` is git-ignored, so your secrets are not uploaded.

## Step 6. Deploy on Render (public URL)
1. Sign in to https://render.com with GitHub. **New > Blueprint** and choose your repo (it reads `render.yaml`),
   or **New > Web Service** with build command `echo ok` and start command `python server.py`.
2. Fill in the environment variables: the three passwords, `ANTHROPIC_API_KEY`, `AGENCY_TZ` (for example
   `Asia/Kolkata`), `SHEETS_WEBHOOK_URL`, `SHEETS_SECRET`, `REPORT_TOKEN`.
3. After the first deploy, set `PUBLIC_URL` to your Render URL (for example `https://cybercomply-agency.onrender.com`)
   and redeploy. Task links in the Sheet use it.
4. Go back to the Apps Script `CONFIG`, set `SERVER_URL` to the same URL, and **Deploy > Manage deployments >
   Edit > New version** so the change takes effect.
5. Open `https://YOUR-URL/api/health`. It should show `"ok": true`, `"llm": true`, `"sheets": true`.

### Free-tier warnings
- Render's free service **sleeps after about 15 minutes idle** and its disk is **wiped on restart**. The app
  rebuilds tasks and findings from the Google Sheet when it starts empty, so the dashboard keeps matching the ledger.
  Task output text is not stored in the Sheet; only its summary is, so for a full demo avoid restarts or add a
  paid persistent disk (set `DB_PATH` to the disk path).
- Before recording the video, open the site a minute early to wake it up. A free monitor such as UptimeRobot hitting
  `/api/health` every 5 minutes keeps it awake.
- The daily email works even if the server slept: the Apps Script trigger wakes it and retries.

## Step 7. Email evidence (3 different days)
Deploy early. The daily trigger sends one bulletin per day. Screenshot the email on three different days. Pressing
**Email today's report now** more than once on the same day does not count as different days.

## Step 8. Screen recording checklist (8-15 minutes)
1. Terminal: `python tests/test_end_to_end.py`, then show the project files and `.installed.json`.
2. Show the Google Sheet and a daily email.
3. Hosted dashboard: sign in; assign a task to the PM and one to an employee; watch them go
   Queued > In Progress > Completed (open the task drawer); show a Blocked task and re-queue it.
4. Reports: daily and weekly, charts, CSV export, Print / save as PDF.
5. Chat with the PM: ask the example questions, then "Assign a new task to the Policy Writer: write 3 short security policies, due tomorrow",
   and show the new task on the board and in the Sheet. Open an employee chat. Reload to show saved history.
6. Sign in as `auditor` and show that creating tasks is refused.

## Submission checklist
1. Approved proposal. 2. Agency plan with workflow diagram. 3. Public dashboard URL + the three logins.
4. Google Sheet (view link). 5. Three daily email screenshots. 6. This GitHub repo. 7. Video. 8. PowerPoint.

## How the pieces fit
```
Boss / User  --> Dashboard (static/) --> server.py API --> SQLite (data/)
                                              |                |
                    chat.py (tool calls) <----+---- worker.py (employees pick up Queued tasks, call the LLM)
                                              |
                      sheets.py --> Apps Script --> Google Sheet ledger  +  daily email
```
- `cybercomply/queries.py` computes every number. The dashboard, reports, email and chat all use it, so they agree.
- Agents are told to use only the information in the task. If it is missing they mark the task **Blocked** with a
  reason instead of inventing findings. QA reviews every auditor finding.
- If the LLM is unreachable the PM chat falls back to rule-based answers from the same data and says so.

## Troubleshooting
| Problem | Fix |
|---|---|
| Tasks turn Blocked with "ANTHROPIC_API_KEY is not set" | Set the key and restart |
| Top bar says "Google Sheet: not connected" | Set `SHEETS_WEBHOOK_URL` and `SHEETS_SECRET` |
| "Google Sheet: error, retrying" | Hover the pill for the error. Usually the secret differs between Code.gs and the server, or the web app is not deployed with access "Anyone" |
| Sheet rows missing | Reports > Integrations > Sync all to Sheet now |
| Charts blank | The browser must be online to load Chart.js |
| Times look wrong | Set `AGENCY_TZ` to your time zone |

## Adapting to the `ai-employees` repository
`.installed.json` is generated from `cybercomply/agents.py` (`python scripts/export_installed.py`). Your course
repo may expect a different field layout, so compare it with the repo's own example and rename keys if needed.
