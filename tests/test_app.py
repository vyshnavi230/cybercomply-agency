from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def test_required_project_files_exist():
    required = ["server.py", "static/app.js", "requirements.txt", "Dockerfile", "docker-compose.yml", ".env.example", "INSTALL.md", "README.md", "setup.bat", "run.bat", "setup.sh", "run.sh"]
    for rel in required:
        assert (ROOT / rel).exists(), f"Missing required file: {rel}"

def test_no_hardcoded_secrets_in_env_example():
    content = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "your_gemini_api_key_here" in content
    assert "change_me_" in content

def test_frontend_has_all_three_role_views():
    js = (ROOT / "static/app.js").read_text(encoding="utf-8")
    for fn in ["viewTeam", "viewOwnerRequests", "viewUserRequests", "viewAuditOverview", "viewAuditFindings", "viewAuditLedger"]:
        assert fn in js, f"Missing frontend view function: {fn}"

def test_auditor_ledger_has_no_eff_reference_error():
    js = (ROOT / "static/app.js").read_text(encoding="utf-8")
    start = js.index("function viewAuditLedger()")
    block = js[start:start + 700]
    assert "pill(t.status)" in block
    assert "pill(eff.status)" not in block

def test_client_request_completed_status_preserved():
    js = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert "if (clientTask.status === 'Completed') return clientTask;" in js
