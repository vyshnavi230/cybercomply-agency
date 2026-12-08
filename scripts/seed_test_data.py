#!/usr/bin/env python3
"""Load realistic TEST SCENARIOS into a running CyberComply instance through its real API, then (optionally)
wait for the AI employees to process them and ask the PM the assignment's example questions.

    python scripts/seed_test_data.py --base http://localhost:8000 --user owner --password '...' --wait --ask

The company below ("Acme Test Ltd") and every record is fictional sample INPUT. All results (findings, QA verdicts,
documents, statuses) are produced live by the agents, nothing is hard-coded. Credentials in the samples are fake."""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

SCENARIOS = [
    ("pm", "High", "Run a SOC 2 readiness review for Acme Test Ltd",
     "Acme Test Ltd is a 25-person SaaS startup (fictional). Stack: AWS, GitHub, Slack, Google Workspace. Vendors: "
     "Stripe (payments), Mailchimp (marketing email), AnalyticsCo (product analytics). Known issues the Boss is worried "
     "about: contractors may not have MFA, the customer-exports S3 bucket was created by an intern, and offboarding is "
     "informal. Plan the work across the specialists and copy the relevant facts into each sub-task."),
    ("iam", "High", "Quarterly access review: user export",
     "Review this user export (fictional) against SOC 2 CC6.1-CC6.3.\n"
     "user | role | last_login | mfa\n"
     "a.shah | admin | 2026-11-24 | yes\n"
     "old.contractor | admin | 2025-01-14 | no\n"
     "m.lopez | developer | 2026-11-23 | yes\n"
     "ci-bot | admin | 2026-11-25 | no (service account)\n"
     "j.kim | finance | 2026-11-20 | yes"),
    ("cloud", "Critical", "Review S3 bucket policy and security group",
     'Bucket acme-test-customer-exports policy: {"Effect":"Allow","Principal":"*","Action":"s3:GetObject",'
     '"Resource":"arn:aws:s3:::acme-test-customer-exports/*"}. Default encryption: not set. Access logging: off.\n'
     "Security group sg-web: inbound tcp/22 from 0.0.0.0/0, tcp/443 from 0.0.0.0/0."),
    ("vendor", "Medium", "GDPR vendor review",
     "Vendors (fictional): Stripe - US, DPA signed, SCCs included. Mailchimp - US, DPA NOT signed, processes EU "
     "customer emails. AnalyticsCo - location unknown, no DPA, sub-processor list not provided."),
    ("code", "High", "Review commit excerpt for secrets",
     'Excerpt (fictional, fake values):\nAWS_ACCESS_KEY_ID = "AKIATESTFAKE0000EXAMPLE"\nrequests.get(url, verify=False)\n'
     'MAX_RETRIES = 3\nDB_PASSWORD = os.environ["DB_PASSWORD"]'),
    ("policy", "Medium", "Draft an Access Control Policy",
     "Draft a one-page Access Control Policy for Acme Test Ltd mapped to SOC 2 CC6 and ISO 27001 A.9: joiner/mover/leaver, "
     "MFA, least privilege, quarterly reviews."),
    ("iam", "Low", "Review our offboarding process",
     "Please review our offboarding process."),      # deliberately gives no evidence: the agent should mark it Blocked
    ("evidence", "Low", "Compile access-control evidence pack",
     "Compile an evidence pack for the access-control controls from the completed work and findings in CONTEXT."),
]

QUESTIONS = [
    "How many projects/tasks are currently running?",
    "What is the status of the audit team? How many findings were logged today? Give me the details.",
    "Which tasks are blocked, and why?",
    "Which employee completed the most tasks this week?",
    "Assign a new task to the Policy Writer: write 3 short security policies for our new service, due tomorrow.",
]


class Client:
    def __init__(self, base):
        self.base, self.cookie = base.rstrip("/"), None

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Cookie": self.cookie} if self.cookie else {})})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.headers.get("Set-Cookie"):
                    self.cookie = r.headers["Set-Cookie"].split(";")[0]
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            sys.exit(f"HTTP {e.code} on {path}: {e.read().decode()[:200]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--user", default="owner")
    ap.add_argument("--password", required=True)
    ap.add_argument("--wait", action="store_true", help="wait until every task is Completed or Blocked")
    ap.add_argument("--ask", action="store_true", help="ask the PM the example questions afterwards")
    a = ap.parse_args()
    c = Client(a.base)
    c.call("POST", "/api/login", {"username": a.user, "password": a.password})
    due = (date.today() + timedelta(days=3)).isoformat()
    print(f"Seeding {len(SCENARIOS)} test scenarios into {a.base}\n")
    for agent, prio, title, desc in SCENARIOS:
        t = c.call("POST", "/api/tasks", {"agent": agent, "title": title, "description": desc, "priority": prio, "deadline": due})
        print(f"  {t['id']}  {t['agent_name']:<18} {prio:<8} {title}")
    if a.wait:
        print("\nWaiting for the AI employees...")
        while True:
            counts = c.call("GET", "/api/tasks")["counts"]
            print(f"  queued {counts['Queued']}  in progress {counts['In Progress']}  blocked {counts['Blocked']}  completed {counts['Completed']}")
            if counts["Queued"] == 0 and counts["In Progress"] == 0:
                break
            time.sleep(8)
        print("\nResults:")
        for t in c.call("GET", "/api/tasks")["tasks"][::-1]:
            extra = f"  <- {t['blocked_reason']}" if t["status"] == "Blocked" else ""
            print(f"  {t['id']}  {t['status']:<11} {t['agent_name']:<18} {t['title']}{extra}")
        fs = c.call("GET", "/api/findings")["findings"]
        print(f"\nFindings (QA-confirmed or pending): {len(fs)}")
        for f in fs:
            print(f"  {f['id']} [{f['severity']}] {f['control']} ({f['agent_name']}, QA {f['qa_status']}): {f['description']}")
    if a.ask:
        print("\nAsking the Project Manager (answers come from the live ledger):")
        for q in QUESTIONS:
            print(f"\nBoss: {q}\nPM:   " + c.call("POST", "/api/chat/pm", {"message": q})["reply"].replace("\n", "\n      "))


if __name__ == "__main__":
    main()
