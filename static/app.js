/* CyberComply Boss Command Center: talks only to the live /api backend. No hard-coded data. */
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = s => s ? new Date(s).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'}) : 'â€“';
const STATUSES = ['Queued', 'In Progress', 'Blocked', 'Completed'];
const PRIORITIES = ['Low', 'Medium', 'High', 'Critical'];
const QUESTIONS = [
  'How many tasks are currently running?',
  'What is the status of the audit team? How many findings were logged today? Give me the details.',
  'Which tasks are blocked, and why?',
  'Which employee completed the most tasks this week?',
  'Assign a new task to the Policy Writer: write 3 short security policies for our new service, due tomorrow.'
];
const PRESET_SCENARIOS = [
  {
    label: '1. Full SOC 2 & GDPR Multi-Agent Audit (PM Orchestrator)',
    agent: 'pm',
    priority: 'High',
    title: 'Full SOC 2 and GDPR compliance audit for Acme Cloud',
    description: 'Perform a complete multi-domain audit and generate remediation policies:\n1) AWS S3 bucket acme-prod-backups has public-read ACL and root MFA is disabled;\n2) App config contains AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE and DB_PASSWORD="admin123";\n3) Vendor AnalyticsCo processes EU user emails without a signed GDPR Art. 28 DPA.'
  },
  {
    label: '2. IAM Access & Root MFA Privilege Audit (IAM Auditor)',
    agent: 'iam',
    priority: 'High',
    title: 'Audit AWS IAM users, root MFA, and stale admin keys',
    description: 'Review IAM user export:\n- root-account: MFA=Disabled, LastLogin=2026-12-10\n- dev-contractor-01: Policy=AdministratorAccess, MFA=Disabled, AccessKeyAge=240 days\n- ci-deploy-bot: Policy=PowerUserAccess, UnusedSince=2026-06-01\nIdentify SOC 2 CC6.1 / CC6.2 violations and least-privilege remediation steps.'
  },
  {
    label: '3. Cloud S3 Bucket & Firewall Exposure Audit (Cloud Inspector)',
    agent: 'cloud',
    priority: 'High',
    title: 'Inspect AWS S3 bucket ACLs and security group ingress rules',
    description: 'Review cloud infrastructure posture:\n- S3 bucket "acme-customer-pii-2026" has public-read ACL enabled and server-side encryption disabled.\n- Security group sg-0912a allows 0.0.0.0/0 inbound on port 22 (SSH) and port 5432 (PostgreSQL).\n- RDS snapshot "prod-db-snap-11" is shared publicly.'
  },
  {
    label: '4. Production Secret & Credential Leak Scan (Code Hunter)',
    agent: 'code',
    priority: 'Critical',
    title: 'Scan deployment config for exposed credentials and API keys',
    description: 'Audit this deployment configuration for hardcoded secrets:\nAWS_ACCESS_KEY_ID="AKIAIOSFODNN7EXAMPLE"\nAWS_SECRET_ACCESS_KEY="REDACTED_AWS_SECRET_EXAMPLE"\nPAYMENT_LIVE_KEY="REDACTED_PAYMENT_LIVE_KEY_EXAMPLE"\nDATABASE_URL="postgres://admin:SuperSecret123@prod-db.internal:5432/users"'
  },
  {
    label: '5. Third-Party Vendor Privacy & DPA Review (Vendor Evaluator)',
    agent: 'vendor',
    priority: 'Medium',
    title: 'Evaluate vendor AnalyticsCo GDPR Art. 28 and SOC 2 posture',
    description: 'Vendor AnalyticsCo ingests EU customer email addresses and behavioral telemetry. No signed Data Processing Addendum (DPA) is on file, sub-processor list is missing, data retention is indefinite, and SOC 2 Type II report expired 8 months ago.'
  },
  {
    label: '6. False-Positive & Finding Verification Review (QA Reviewer)',
    agent: 'qa',
    priority: 'Medium',
    title: 'Validate recent audit findings for false positives and control mapping',
    description: 'Review these reported findings before executive sign-off:\n1) Public S3 bucket containing customer PII (confirm severity and SOC 2 CC6.1 mapping);\n2) Test fixture file tests/mock_keys.json containing dummy string "EXAMPLE_ONLY_NOT_REAL" (verify whether false positive);\n3) Root account without MFA enabled.'
  },
  {
    label: '7. SOC 2 Incident Response & Key Rotation Policy (Policy Writer)',
    agent: 'policy',
    priority: 'Medium',
    title: 'Draft Incident Response and Credential Rotation Policy (SOC 2 / GDPR)',
    description: 'Write a concise, audit-ready Incident Response & Secret Rotation SOP covering:\n- Immediate revocation and rotation of exposed cloud/API keys within 1 hour;\n- Mandatory MFA enforcement across all privileged accounts;\n- 72-hour GDPR supervisory authority breach notification workflow.'
  },
  {
    label: '8. Executive SOC 2 & ISO 27001 Readiness Packet (Evidence Analyst)',
    agent: 'evidence',
    priority: 'High',
    title: 'Compile SOC 2 Type II and ISO 27001 audit readiness summary',
    description: 'Consolidate current ledger tasks, open Critical/High findings, and remediation policies into an executive audit readiness briefing mapped to SOC 2 (CC6.1, CC6.6, CC7.2) and ISO 27001 (A.9, A.12, A.18).'
  }
];
const state = {me: null, view: 'team', filters: {}, period: 'today', thread: 'pm', timer: null, drawerTimer: null};
let AGENTS = [];
const charts = {};

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || 'GET', credentials: 'same-origin',
    headers: opts.body ? {'Content-Type': 'application/json'} : {},
    body: opts.body ? JSON.stringify(opts.body) : undefined
  });
  let data = {};
  try { data = await res.json(); } catch (_) {}
  if (res.status === 401 && path !== '/api/login' && path !== '/api/me') showLogin();
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}
const can = p => state.me && state.me.permissions.includes(p);
function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.classList.remove('hidden');
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add('hidden'), 3500);
}
function md(text) {
  let h = esc(text || '');
  h = h.replace(/^### (.*)$/gm, '<h3>$1</h3>').replace(/^## (.*)$/gm, '<h2>$1</h2>').replace(/^# (.*)$/gm, '<h1>$1</h1>')
       .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`\n]+)`/g, '<code>$1</code>');
  return h.replace(/(?:^|\n)((?:[-*] .*(?:\n|$))+)/g, (m, block) =>
    '\n<ul>' + block.trim().split('\n').map(l => '<li>' + l.replace(/^[-*] /, '') + '</li>').join('') + '</ul>');
}
function live(fn, ms) {
  clearInterval(state.timer);
  const run = () => Promise.resolve().then(fn).catch(() => {});
  run(); state.timer = setInterval(run, ms);
}
const pill = s => `<span class="status s-${esc(s)}">${esc(s)}</span>`;

/* ---------------- auth ---------------- */
function showLogin() {
  clearInterval(state.timer); clearInterval(state.topTimer);
  $('#app').classList.add('hidden'); $('#login').classList.remove('hidden'); $('#drawer').classList.add('hidden');
}
$('#loginForm').onsubmit = async e => {
  e.preventDefault(); $('#loginErr').textContent = '';
  try {
    state.me = await api('/api/login', {method: 'POST', body: {username: $('#lu').value.trim(), password: $('#lp').value}});
    $('#lp').value = ''; startApp();
  } catch (err) { $('#loginErr').textContent = err.message; }
};
$('#logout').onclick = async () => { await api('/api/logout', {method: 'POST', body: {}}).catch(() => {}); state.me = null; showLogin(); };

async function startApp() {
  $('#login').classList.add('hidden'); $('#app').classList.remove('hidden');
  $('#who').innerHTML = `${esc(state.me.display)}<br><span class="muted">${esc(state.me.role)} access</span>`;
  AGENTS = (await api('/api/agents')).agents;
  setupRoleUI();
  go(state.view);
  if (state.me.role === 'owner') {
    refreshTop(); clearInterval(state.topTimer); state.topTimer = setInterval(refreshTop, 6000);
  } else {
    $('#counters').innerHTML = '';
    $('#sheetState').className = 'pill ok';
    $('#sheetState').textContent = state.me.role === 'auditor' ? 'Read-Only Auditor Mode' : 'Client Request Portal';
  }
  openFromHash();
}
async function refreshTop() {
  try {
    const [a, s] = await Promise.all([api('/api/agents'), api('/api/sheet/status')]);
    const c = a.counts;
    $('#counters').innerHTML = [['In Progress', c['In Progress']], ['Queued', c.Queued], ['Blocked', c.Blocked], ['Completed', c.Completed]]
      .map(([k, v]) => `<div class="count"><b>${v}</b>${k}</div>`).join('');
    const el = $('#sheetState');
    if (!s.configured) { el.className = 'pill warn'; el.textContent = 'Google Sheet: not connected'; }
    else if (s.last_error) { el.className = 'pill bad'; el.textContent = 'Google Sheet: error, retrying'; el.title = s.last_error; }
    else { el.className = 'pill ok'; el.textContent = s.pending ? `Google Sheet: syncing (${s.pending})` : 'Google Sheet: in sync'; }
  } catch (_) {}
}

/* ---------------- navigation ---------------- */
$('#nav').onclick = e => { const b = e.target.closest('button[data-view]'); if (b) go(b.dataset.view); };
function go(view) {
  state.view = view; clearInterval(state.timer);
  document.querySelectorAll('#nav button').forEach(b => b.classList.toggle('active', b.dataset.view === view));
  ({team: viewTeam, assign: viewAssign, board: viewBoard, requests: viewOwnerRequests, reports: viewReports, chat: viewChat, user_submit: viewUserSubmit, user_requests: viewUserRequests, audit_overview: viewAuditOverview, audit_findings: viewAuditFindings, audit_ledger: viewAuditLedger})[view]();
}
$('#view').addEventListener('click', e => {
  const t = e.target.closest('[data-task]'); if (t) { e.preventDefault(); e.stopPropagation(); return openTask(t.dataset.task); }
  const r = e.target.closest('[data-retry]'); if (r) { e.preventDefault(); e.stopPropagation(); api(`/api/tasks/${r.dataset.retry}/requeue`, {method: 'POST', body: {note: 'Retried from task board'}}).then(() => { toast(r.dataset.retry + ' re-queued'); refreshTop(); }).catch(err => toast(err.message)); return; }
  const c = e.target.closest('[data-chat]'); if (c) { state.thread = c.dataset.chat; go('chat'); }
});

/* ---------------- E. employees ---------------- */
function viewTeam() {
  $('#view').innerHTML = `<div class="two"><div><h2>Employees</h2><div id="cards" class="grid cards"></div></div>
    <div class="card"><h3>Live activity</h3><div id="feed" class="feed"></div></div></div>`;
  live(async () => {
    const [a, e] = await Promise.all([api('/api/agents'), api('/api/events')]);
    AGENTS = a.agents;
    $('#cards').innerHTML = a.agents.map(o => `<div class="card agent clickable" data-chat="${esc(o.id)}">
      <div class="row between"><h3>${esc(o.name)}</h3><span class="status ${o.status}">${o.status}</span></div>
      <div class="role">${esc(o.title)}</div>
      <div class="kv"><span>Current task</span><span>${o.current_task ? `<a href="#task=${esc(o.current_task.id)}" data-task="${esc(o.current_task.id)}">${esc(o.current_task.id)}</a> ${esc(o.current_task.title)}` : 'None'}</span>
      <span>Queued</span><span>${o.queued}</span><span>Blocked</span><span>${o.blocked}</span>
      <span>Output today</span><span>${o.output_today} task${o.output_today === 1 ? '' : 's'}${o.findings_today ? `, ${o.findings_today} finding${o.findings_today === 1 ? '' : 's'}` : ''}</span></div></div>`).join('');
    $('#feed').innerHTML = e.events.length ? e.events.map(ev => `<div><time>${esc(fmt(ev.ts))}</time>${esc(ev.message)}</div>`).join('')
      : '<div class="empty">No activity yet. Assign a task to get started.</div>';
  }, 5000);
}

/* ---------------- A. assign ---------------- */
function viewAssign() {
  if (!can('assign')) { $('#view').innerHTML = '<div class="card"><h2>Assign task</h2><p class="muted">Your account is read-only, so it cannot assign tasks.</p></div>'; return; }
  $('#view').innerHTML = `<div class="two"><form id="taskForm" class="card"><h2>Assign a task</h2>
    <label>Load Demo Scenario (optional)<select id="presetSelect"><option value="">-- Choose a preset audit scenario --</option>${PRESET_SCENARIOS.map((s, idx) => `<option value="${idx}">${esc(s.label)}</option>`).join('')}</select></label>
    <label>Title<input name="title" maxlength="140" required></label>
    <label>Description (paste evidence or attach a file below)<textarea name="description" required></textarea></label>
    <label>Attach Evidence File (.json, .yaml, .env, .tf, .txt, .md, .csv)<input type="file" id="evidenceFile" accept=".json,.yaml,.yml,.env,.tf,.txt,.md,.csv,.log,.xml"></label>
    <div class="filters"><label>Assign to<select name="agent">${AGENTS.map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('')}</select></label>
    <label>Priority<select name="priority">${PRIORITIES.map(p => `<option ${p === 'Medium' ? 'selected' : ''}>${p}</option>`).join('')}</select></label>
    <label>Deadline<input type="date" name="deadline"></label></div>
    <p id="formErr" class="error"></p><button class="btn primary" type="submit">Assign task</button></form>
    <div class="card"><h3>Latest tasks</h3><div id="latest"></div></div></div>`;
  $('#presetSelect').onchange = e => {
    const idx = e.target.value;
    if (idx === '') return;
    const s = PRESET_SCENARIOS[Number(idx)];
    const form = $('#taskForm');
    form.title.value = s.title;
    form.description.value = s.description;
    form.priority.value = s.priority;
    const opt = [...form.agent.options].find(o => o.value === s.agent || o.value.includes(s.agent));
    if (opt) form.agent.value = opt.value;
    toast('Loaded preset: ' + s.title);
  };
  $('#evidenceFile').onchange = async e => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const text = await file.text();
    const snippet = text.slice(0, 12000);
    const desc = $('#taskForm').description;
    desc.value = (desc.value ? desc.value.trim() + '\n\n' : '') + `--- Attached File: ${file.name} ---\n${snippet}`;
    toast(`Attached ${file.name} (${file.size} bytes)`);
  };
  $('#taskForm').onsubmit = async e => {
    e.preventDefault(); const f = new FormData(e.target); $('#formErr').textContent = '';
    try {
      const t = await api('/api/tasks', {method: 'POST', body: Object.fromEntries(f)});
      toast(`${t.id} assigned to ${t.agent_name}. It is Queued and logged in the ledger.`); e.target.reset(); refreshTop(); loadLatest();
    } catch (err) { $('#formErr').textContent = err.message; }
  };
  const loadLatest = async () => {
    const d = await api('/api/tasks');
    $('#latest').innerHTML = d.tasks.slice(0, 10).map(t => `<div class="task" data-task="${esc(t.id)}"><div class="row between"><b>${esc(t.id)}</b>${pill(t.status)}</div>
      ${esc(t.title)}<div class="meta">${esc(t.agent_name)}</div></div>`).join('') || '<div class="empty">No tasks yet.</div>';
  };
  live(loadLatest, 5000);
}

/* ---------------- B. board ---------------- */
function viewBoard() {
  const f = state.filters;
  $('#view').innerHTML = `<h2>Task board</h2><div class="filters">
    <label>Employee<select id="fAgent"><option value="">All</option>${AGENTS.map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('')}</select></label>
    <label>Status<select id="fStatus"><option value="">All</option>${STATUSES.map(s => `<option>${s}</option>`).join('')}</select></label>
    <label>Priority<select id="fPriority"><option value="">All</option>${PRIORITIES.map(s => `<option>${s}</option>`).join('')}</select></label>
    <label>Created on<input type="date" id="fDate"></label><label>Search<input id="fQ" placeholder="title, text or ID"></label></div>
    <div id="board" class="board"></div>`;
  const map = {fAgent: 'agent', fStatus: 'status', fPriority: 'priority', fDate: 'date', fQ: 'q'};
  for (const [id, key] of Object.entries(map)) {
    const el = $('#' + id); el.value = f[key] || '';
    el.addEventListener(id === 'fQ' ? 'input' : 'change', () => { f[key] = el.value; load(); });
  }
  const load = async () => {
    const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
    const d = await api('/api/tasks' + (qs ? '?' + qs : ''));
    $('#board').innerHTML = STATUSES.map(s => {
      const ts = d.tasks.filter(t => t.status === s);
      return `<div class="col"><h3>${s}<span class="muted">${ts.length}</span></h3>${ts.map(t => `<div class="task" data-task="${esc(t.id)}">
        <div class="row between"><b>${esc(t.id)}</b><span class="pr-${esc(t.priority)}">${esc(t.priority)}</span></div>${esc(t.title)}
        <div class="meta">${esc(t.agent_name)}${t.deadline ? ' Â· due ' + esc(t.deadline) : ''}</div>
        ${t.blocked_reason ? `<div class="meta sev-CRITICAL">${esc(t.blocked_reason)}</div>` : ''}${t.status === 'Blocked' && can('manage') ? `<button type="button" class="btn small" style="margin-top:.4rem" data-retry="${esc(t.id)}">Retry task</button>` : ''}</div>`).join('') || '<div class="empty">Nothing here</div>'}</div>`;
    }).join('');
  };
  live(load, 5000);
}

/* ---------------- task drawer ---------------- */
async function openTask(id) {
  history.replaceState(null, '', '#task=' + id);
  $('#drawer').classList.remove('hidden');
  const render = async () => {
    const d = await api('/api/tasks/' + encodeURIComponent(id)); const t = d.task;
    $('#drawerBody').innerHTML = `<h2>${esc(t.id)} ${pill(t.status)}</h2><h3>${esc(t.title)}</h3>
      <div class="kv"><span>Employee</span><span>${esc(t.agent_name)}</span><span>Assigned by</span><span>${esc(t.assigned_by)}</span>
      <span>Priority</span><span>${esc(t.priority)}</span><span>Deadline</span><span>${esc(t.deadline || 'None')}</span>
      <span>Created</span><span>${esc(fmt(t.created_at))}</span><span>Started</span><span>${esc(fmt(t.started_at))}</span>
      <span>Completed</span><span>${esc(fmt(t.completed_at))}</span><span>Turnaround</span><span>${t.turnaround_min != null ? t.turnaround_min + ' min' : 'â€“'}</span>
      ${d.parent ? `<span>Created from</span><span><a href="#task=${esc(d.parent.id)}" data-task="${esc(d.parent.id)}">${esc(d.parent.id)}</a></span>` : ''}</div>
      ${t.blocked_reason ? `<p class="card sev-CRITICAL"><b>Blocked:</b> ${esc(t.blocked_reason)}</p>` : ''}
      ${t.status === 'Blocked' && can('manage') ? `<div class="card"><label>Add the missing information<textarea id="rqNote"></textarea></label>
        <button class="btn primary" id="rqBtn">Re-queue task</button></div>` : ''}
      <h3 style="margin-top:1rem">Description</h3><div class="out md">${esc(t.description)}</div>
      <h3 style="margin-top:1rem">Output</h3><div class="out md">${t.output ? md(t.output) : '<span class="muted">No output yet.</span>'}</div>
      ${d.findings.length ? `<h3 style="margin-top:1rem">Findings</h3>${d.findings.map(f => `<div class="card" style="margin-bottom:.5rem"><b class="sev-${esc(f.severity)}">${esc(f.severity)}</b> ${esc(f.control)} <span class="muted">${esc(f.id)} Â· QA ${esc(f.qa_status)}</span>
        <div>${esc(f.description)}</div><div class="muted">Fix: ${esc(f.recommendation)}</div></div>`).join('')}` : ''}
      ${d.children.length ? `<h3 style="margin-top:1rem">Follow-up tasks</h3>${d.children.map(c => `<div class="task" data-task="${esc(c.id)}"><b>${esc(c.id)}</b> ${pill(c.status)} ${esc(c.agent_name)}: ${esc(c.title)}</div>`).join('')}` : ''}`;
    const rq = $('#rqBtn');
    if (rq) rq.onclick = async () => { try { await api(`/api/tasks/${id}/requeue`, {method: 'POST', body: {note: $('#rqNote').value}}); toast(id + ' re-queued'); render(); refreshTop(); } catch (e) { toast(e.message); } };
    return t.status;
  };
  clearInterval(state.drawerTimer);
  try {
    let st = await render();
    state.drawerTimer = setInterval(async () => { try { st = await render(); } catch (_) {} }, 4000);
  } catch (e) { $('#drawerBody').innerHTML = `<p class="error">${esc(e.message)}</p>`; }
}
$('#drawer').addEventListener('click', e => { const t = e.target.closest('[data-task]'); if (t) { e.preventDefault(); openTask(t.dataset.task); } });
$('#drawerClose').onclick = () => { $('#drawer').classList.add('hidden'); clearInterval(state.drawerTimer); history.replaceState(null, '', location.pathname); };
function openFromHash() { const m = location.hash.match(/^#task=(T-\d+)$/); if (m && state.me) openTask(m[1]); }
window.addEventListener('hashchange', openFromHash);

/* ---------------- C. reports ---------------- */
function chart(id, type, labels, datasets) {
  const el = document.getElementById(id); if (!el) return;
  if (typeof Chart === 'undefined') { el.parentElement.innerHTML = '<div class="empty">Charts need internet access to load Chart.js.</div>'; return; }
  if (charts[id] && charts[id].canvas !== el) { charts[id].destroy(); delete charts[id]; }
  if (charts[id]) { charts[id].data.labels = labels; charts[id].data.datasets = datasets; charts[id].update('none'); return; }
  const axis = {ticks: {color: '#8b98a8', precision: 0}, grid: {color: '#1c2733'}};
  charts[id] = new Chart(el, {type, data: {labels, datasets}, options: {responsive: true, maintainAspectRatio: false,
    plugins: {legend: {labels: {color: '#8b98a8'}}}, scales: type === 'doughnut' ? {} : {x: axis, y: {...axis, beginAtZero: true}}}});
}
function viewReports() {
  const p = state.period;
  $('#view').innerHTML = `<div class="row between"><h2>Reports</h2><div class="row no-print">
    <button class="btn small ${p === 'today' ? 'primary' : ''}" data-p="today">Daily</button><button class="btn small ${p === 'week' ? 'primary' : ''}" data-p="week">Weekly</button>
    ${can('export') ? `<a class="btn small" href="/api/export/tasks.csv">Tasks CSV</a><a class="btn small" href="/api/export/findings.csv">Findings CSV</a><a class="btn small" href="/api/export/agents.csv?period=${p}">Employees CSV</a>` : ''}
    <button class="btn small" onclick="window.print()">Print / save as PDF</button></div></div>
    <div id="stats" class="stats" style="margin:1rem 0"></div>
    <div class="charts"><div class="card"><h3>Tasks by status (now)</h3><div class="chart-box"><canvas id="cStatus"></canvas></div></div>
    <div class="card"><h3>Tasks completed per employee</h3><div class="chart-box"><canvas id="cAgents"></canvas></div></div>
    <div class="card"><h3>Open findings by severity</h3><div class="chart-box"><canvas id="cSev"></canvas></div></div>
    <div class="card"><h3>Last 7 days</h3><div class="chart-box"><canvas id="cTrend"></canvas></div></div></div>
    <div class="card scroll" style="margin-top:1rem"><h3>Employee report</h3><div id="agentTable"></div></div>
    <div class="card scroll" style="margin-top:1rem"><h3>Findings</h3><div id="findings"></div></div>
    ${can('manage') ? '<div class="card no-print" style="margin-top:1rem"><h3>Integrations</h3><div id="integ"></div></div>' : ''}`;
  $('#view').querySelectorAll('[data-p]').forEach(b => b.onclick = () => { state.period = b.dataset.p; viewReports(); });
  live(async () => {
    const [r, fd, sh] = await Promise.all([api('/api/reports/agency?period=' + p), api('/api/findings'), api('/api/sheet/status')]);
    const lbl = p === 'today' ? 'today' : 'this week', ob = r.open_findings_by_severity;
    $('#stats').innerHTML = [[`Tasks created ${lbl}`, r.tasks_created], [`Tasks completed ${lbl}`, r.tasks_completed],
      ['Average turnaround', r.avg_turnaround_min != null ? r.avg_turnaround_min + ' min' : 'â€“'], [`Findings ${lbl}`, r.findings_period],
      ['Open critical findings', ob.CRITICAL], ['Audit readiness', r.readiness + '%']]
      .map(([k, v]) => `<div class="card"><div class="stat">${esc(v)}</div><div class="label">${esc(k)}</div></div>`).join('');
    const c = r.current;
    chart('cStatus', 'doughnut', STATUSES, [{data: STATUSES.map(s => c[s]), backgroundColor: ['#475569', '#38bdf8', '#f87171', '#34d399'], borderWidth: 0}]);
    chart('cAgents', 'bar', r.agents.map(a => a.name), [{label: 'Completed', data: r.agents.map(a => a.completed), backgroundColor: '#38bdf8'}]);
    chart('cSev', 'doughnut', ['Critical', 'Medium', 'Low'], [{data: [ob.CRITICAL, ob.MEDIUM, ob.LOW], backgroundColor: ['#f87171', '#fbbf24', '#34d399'], borderWidth: 0}]);
    chart('cTrend', 'line', r.trend.map(d => d.date.slice(5)), [
      {label: 'Tasks completed', data: r.trend.map(d => d.completed), borderColor: '#38bdf8', tension: .3},
      {label: 'Findings', data: r.trend.map(d => d.findings), borderColor: '#fbbf24', tension: .3}]);
    $('#agentTable').innerHTML = `<table><tr><th>Employee</th><th>Completed</th><th>Pending</th><th>Blocked</th><th>Avg turnaround</th><th>KPIs</th></tr>${r.agents.map(a =>
      `<tr><td>${esc(a.name)}<div class="muted">${esc(a.title)}</div></td><td>${a.completed}</td><td>${a.pending}</td><td>${a.blocked}</td>
      <td>${a.avg_turnaround_min != null ? a.avg_turnaround_min + ' min' : 'â€“'}</td><td>${a.kpis.map(k => `${esc(k.label)}: <b>${esc(k.value)}</b>`).join('<br>')}</td></tr>`).join('')}</table>
      <p class="muted">Frameworks: ${Object.entries(r.framework_distribution).map(([k, v]) => `${esc(k)} ${v}`).join(', ') || 'no findings yet'}</p>`;
    $('#findings').innerHTML = fd.findings.length ? `<table><tr><th>ID</th><th>Severity</th><th>Control</th><th>Finding</th><th>Employee</th><th>QA</th><th>Status</th></tr>${fd.findings.slice(0, 60).map(f =>
      `<tr><td><a href="#task=${esc(f.task_id)}" data-task="${esc(f.task_id)}">${esc(f.id)}</a></td><td class="sev-${esc(f.severity)}">${esc(f.severity)}</td><td>${esc(f.control)}</td>
      <td>${esc(f.description)}<div class="muted">Fix: ${esc(f.recommendation)}</div></td><td>${esc(f.agent_name)}</td><td>${esc(f.qa_status)}</td>
      <td>${can('manage') ? `<button class="btn small" data-fid="${esc(f.id)}" data-to="${f.status === 'OPEN' ? 'RESOLVED' : 'OPEN'}">${esc(f.status)}</button>` : esc(f.status)}</td></tr>`).join('')}</table>`
      : '<div class="empty">No findings yet.</div>';
    const integ = $('#integ');
    if (integ) integ.innerHTML = `<p>Google Sheet ledger: <b>${sh.configured ? (sh.last_error ? 'error: ' + esc(sh.last_error) : 'connected, ' + sh.pushed + ' rows pushed') : 'not connected (set SHEETS_WEBHOOK_URL)'}</b></p>
      <div class="row"><button class="btn small" id="syncBtn" ${sh.configured ? '' : 'disabled'}>Sync all to Sheet now</button>
      <button class="btn small" id="mailBtn" ${sh.configured ? '' : 'disabled'}>Email today's report now</button>
      <a class="btn small" href="/api/report/daily" target="_blank" rel="noopener">Preview daily email</a></div>`;
    if ($('#syncBtn')) $('#syncBtn').onclick = async () => { try { await api('/api/sheet/sync', {method: 'POST', body: {}}); toast('Sync queued'); } catch (e) { toast(e.message); } };
    if ($('#mailBtn')) $('#mailBtn').onclick = async () => { try { const m = await api('/api/report/send', {method: 'POST', body: {}}); toast('Sent: ' + m.subject); } catch (e) { toast(e.message); } };
  }, 15000);
  $('#findings').onclick = async e => {
    const b = e.target.closest('[data-fid]'); if (!b) return;
    try { await api(`/api/findings/${b.dataset.fid}/status`, {method: 'POST', body: {status: b.dataset.to}}); toast(b.dataset.fid + ' marked ' + b.dataset.to); viewReports(); } catch (err) { toast(err.message); }
  };
}

/* ---------------- D. chat ---------------- */
function viewChat() {
  const th = state.thread;
  $('#view').innerHTML = `<div class="chat"><div class="threads">${AGENTS.map(a =>
    `<button data-th="${esc(a.id)}" class="${a.id === th ? 'active' : ''}">${esc(a.name)}<div class="muted" style="font-size:.76rem">${a.id === 'pm' ? 'Project Manager' : esc(a.title)}</div></button>`).join('')}</div>
    <div class="chatbox"><div id="msgs" class="msgs"></div>
    ${th === 'pm' ? `<div class="chips">${QUESTIONS.map((q, i) => `<button class="btn small" data-q="${i}">${esc(q.length > 52 ? q.slice(0, 50) + 'â€¦' : q)}</button>`).join('')}</div>` : ''}
    <form id="chatForm" class="compose"><input id="chatIn" placeholder="Ask ${esc((AGENTS.find(a => a.id === th) || {}).name || '')} about its workâ€¦" autocomplete="off" required><button class="btn primary" type="submit">Send</button></form></div></div>`;
  $('.threads').onclick = e => { const b = e.target.closest('[data-th]'); if (b) { state.thread = b.dataset.th; viewChat(); } };
  const box = $('#msgs');
  const add = (role, text) => { const d = document.createElement('div'); d.className = 'msg ' + role; d.innerHTML = role === 'user' ? esc(text) : md(text); box.appendChild(d); box.scrollTop = box.scrollHeight; return d; };
  api('/api/chat/' + th).then(d => {
    d.messages.forEach(m => add(m.role, m.content));
    if (!d.messages.length) add('assistant', th === 'pm' ? 'I answer from the live task ledger. Ask about running or blocked tasks, findings, who is busy, or tell me to assign a task.' : 'Ask me about my current work and recent tasks.');
  }).catch(e => add('assistant', e.message));
  const send = async text => {
    add('user', text); const wait = add('assistant', 'Checking the ledgerâ€¦'); $('#chatIn').disabled = true;
    try { const r = await api('/api/chat/' + th, {method: 'POST', body: {message: text}}); wait.innerHTML = md(r.reply); refreshTop(); }
    catch (e) { wait.textContent = e.message; }
    $('#chatIn').disabled = false; $('#chatIn').focus(); box.scrollTop = box.scrollHeight;
  };
  $('#chatForm').onsubmit = e => { e.preventDefault(); const v = $('#chatIn').value.trim(); if (v) { $('#chatIn').value = ''; send(v); } };
  document.querySelectorAll('[data-q]').forEach(b => b.onclick = () => send(QUESTIONS[b.dataset.q]));
}


/* ---------------- ROLE-BASED DASHBOARDS ---------------- */
function setupRoleUI() {
  const role = (state.me.role || '').toLowerCase();
  const nav = $('#nav');
  if (role === 'owner') {
    nav.innerHTML = `
      <button data-view="team" class="active">Employees</button>
      <button data-view="assign">Assign task</button>
      <button data-view="board">Task board</button>
      <button data-view="requests">Client requests</button>
      <button data-view="reports">Reports</button>
      <button data-view="chat">Chat</button>`;
    state.view = 'team';
  } else if (role === 'auditor') {
    nav.innerHTML = `
      <button data-view="audit_overview" class="active">Audit Overview</button>
      <button data-view="audit_findings">Findings & Controls</button>
      <button data-view="audit_ledger">Evidence Ledger</button>`;
    state.view = 'audit_overview';
  } else {
    nav.innerHTML = `
      <button data-view="user_submit" class="active">Submit Request</button>
      <button data-view="user_requests">My Requests</button>`;
    state.view = 'user_submit';
  }
}

/* ---- USER / CLIENT PORTAL ---- */
const USER_SAMPLE_REQUESTS = [
  {
    label: '1. Q4 AWS S3 Bucket & Root MFA Security Check (High)',
    category: 'Cloud & IAM Security',
    priority: 'High',
    title: 'Q4 AWS S3 Bucket & Root MFA Security Check',
    description: 'Please audit our staging AWS environment before next week\'s customer demo:\n- S3 bucket "acme-staging-uploads-2026" has public-read ACL enabled and no default encryption.\n- IAM user "root-admin" has MFA disabled and last logged in on 2026-12-18.\n- Security group sg-044b allows 0.0.0.0/0 inbound on port 22 (SSH) and port 5432 (PostgreSQL).'
  },
  {
    label: '2. Urgent Check for Exposed Keys in Deployment Config (Critical)',
    category: 'Code / Secret Scan',
    priority: 'Critical',
    title: 'Urgent Check for Exposed Keys in Deployment Config',
    description: 'A developer accidentally pasted this snippet into our internal config file. Please verify the severity and tell us what to rotate:\nAWS_ACCESS_KEY_ID="AKIAIOSFODNN7EXAMPLE"\nAWS_SECRET_ACCESS_KEY="REDACTED_AWS_SECRET_EXAMPLE"\nPAYMENT_LIVE_KEY="REDACTED_PAYMENT_LIVE_KEY_EXAMPLE"\nDATABASE_URL="postgres://admin:ProdPass123!@db.internal:5432/customers"'
  },
  {
    label: '3. New SaaS Vendor Privacy & DPA Review - AnalyticsCo (Medium)',
    category: 'GDPR / Vendor Privacy',
    priority: 'Medium',
    title: 'New SaaS Vendor Privacy & DPA Review (AnalyticsCo)',
    description: 'We want to onboard AnalyticsCo to track EU customer sign-ups and email engagement.\nCurrent status:\n- No signed GDPR Article 28 Data Processing Addendum (DPA) on file.\n- Sub-processor list has not been provided.\n- Their SOC 2 Type II report expired in March 2026.\n- Data retention is set to indefinite.\nPlease advise whether we can approve onboarding or what gaps must be fixed first.'
  },
  {
    label: '4. Draft Incident Response & Secret Rotation SOP (Medium)',
    category: 'Policy Request',
    priority: 'Medium',
    title: 'Draft Incident Response & Secret Rotation SOP',
    description: 'Our enterprise client requested a formal Incident Response & Key Rotation policy for SOC 2 compliance.\nPlease include:\n- 1-hour revocation SLA for leaked API/cloud credentials\n- Mandatory MFA enforcement across all admin accounts\n- 72-hour GDPR breach notification steps'
  },
  {
    label: '5. Pre-Audit Readiness Review for Q1 SOC 2 Type II (High)',
    category: 'SOC 2 Audit Check',
    priority: 'High',
    title: 'Pre-Audit Readiness Review for Q1 SOC 2 Type II',
    description: 'We are preparing for our Q1 SOC 2 Type II audit with our external CPA firm.\nPlease summarize our current control gaps across IAM access reviews, cloud encryption, leaked secrets, and vendor DPAs, and provide a prioritized remediation checklist mapped to SOC 2 CC6.1, CC6.6, and CC7.2.'
  }
];
function viewUserSubmit() {
  $('#view').innerHTML = `
    <div class="two">
      <form id="clientReqForm" class="card">
        <h2>Submit a Compliance Request</h2>
        <p class="muted">Send your security or compliance check request directly to the CyberComply owner. You will receive updates and the final report here.</p>
        <label>Request Subject<input name="title" id="userSubjectInput" list="userSampleList" maxlength="140" placeholder="Type your request or pick from dropdown..." autocomplete="off" required><datalist id="userSampleList">${USER_SAMPLE_REQUESTS.map(r => `<option value="${esc(r.title)}">${esc(r.category)} · ${esc(r.priority)}</option>`).join('')}</datalist></label>
        <label>Category / Framework
          <select name="category">
            <option>SOC 2 Audit Check</option>
            <option>ISO 27001 Review</option>
            <option>GDPR / Vendor Privacy</option>
            <option>Cloud & IAM Security</option>
            <option>Code / Secret Scan</option>
            <option>Policy Request</option>
          </select>
        </label>
        <label>Priority
          <select name="priority">${PRIORITIES.map(p => `<option ${p === 'Medium' ? 'selected' : ''}>${p}</option>`).join('')}</select>
        </label>
        <label>Details & Evidence<textarea name="description" placeholder="Describe what you need CyberComply to check, or attach a config file below..." required></textarea></label>
        <label>Attach File (optional)<input type="file" id="clientFile" accept=".json,.yaml,.yml,.env,.tf,.txt,.md,.csv,.log,.xml"></label>
        <p id="clientFormErr" class="error"></p>
        <button class="btn primary" type="submit">Send Request to CyberComply</button>
      </form>
      <div class="card">
        <h3>How It Works</h3>
        <ol style="padding-left:1.2rem;line-height:1.7" class="muted">
          <li>You submit your request with any relevant logs, configs, or questions.</li>
          <li>The <b>Owner</b> receives it in CyberComply and assigns it to our 8-agent team.</li>
          <li>Once completed and verified by QA, the <b>Owner</b> sends you the final reply.</li>
        </ol>
      </div>
    </div>`;
  $('#clientFile').onchange = async e => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const text = (await file.text()).slice(0, 12000);
    const desc = $('#clientReqForm').description;
    desc.value = (desc.value ? desc.value.trim() + '\n\n' : '') + `--- Attached File: ${file.name} ---\n${text}`;
    toast(`Attached ${file.name}`);
  };
  $('#clientReqForm').onsubmit = async e => {
    e.preventDefault();
    const f = new FormData(e.target);
    const payload = {
      title: `[CLIENT REQUEST] ${f.get('title')}`,
      description: `Submitted by: ${state.me.display} (${state.me.username})\nCategory: ${f.get('category')}\n\n${f.get('description')}`,
      agent: 'pm',
      priority: f.get('priority') || 'Medium'
    };
    try {
      const t = await api('/api/tasks', {method: 'POST', body: payload});
      toast(`Request ${t.id} sent to CyberComply!`);
      e.target.reset();
      go('user_requests');
    } catch (err) { $('#clientFormErr').textContent = err.message; }
  };
}

function viewUserRequests() {
  $('#view').innerHTML = `<div class="card scroll"><h2>My Requests & Replies</h2><div id="myReqs"></div></div>`;
  live(async () => {
    const d = await api('/api/tasks');
    const mine = d.tasks.filter(t => String(t.title || '').startsWith('[CLIENT REQUEST]') || String(t.description || '').includes(`(${state.me.username})`));
    $('#myReqs').innerHTML = mine.length ? `<table><tr><th>ID</th><th>Request</th><th>Status</th><th>Priority</th><th>Owner Reply / Output</th></tr>` +
      mine.map(t => { const eff = latestForClientTask(t, d.tasks); return `<tr>
        <td><b>${esc(t.id)}</b></td>
        <td>${esc(String(t.title || '').replace(/^\[CLIENT REQUEST\]\s*/i, ''))}</td>
        <td>${pill(eff.status)}${eff.id !== t.id ? `<div class="muted" style="font-size:0.75rem">via ${esc(eff.id)}</div>` : ``}</td>
        <td>${esc(t.priority)}</td>
        <td>${eff.output ? md(eff.output) : '<span class="muted">Pending review by Owner…</span>'}</td>
      </tr>`; }).join('') + `</table>` : '<div class="empty">You have not submitted any requests yet. Click "Submit Request" to get started.</div>';
  }, 6000);
}

/* ---- OWNER: CLIENT REQUESTS INBOX ---- */
window.assignClientTask = async function(taskId, agentKey) {
  try {
    const d = await api('/api/tasks');
    const src = d.tasks.find(t => t.id === taskId);
    if (!src) return toast('Task not found');
    const created = await api('/api/tasks', {
      method: 'POST',
      body: {
        title: src.title.replace(/^\[CLIENT REQUEST\]\s*/i, `[${taskId}] `),
        description: src.description,
        agent: agentKey,
        priority: src.priority || 'Medium'
      }
    });
    toast(`Assigned ${created.id} to ${agentKey.toUpperCase()}`);
    if (state.view === 'requests') viewOwnerRequests();
  } catch (err) {
    toast(err.message || 'Could not assign task');
  }
};
function latestForClientTask(clientTask, allTasks) {
  if (clientTask.status === 'Completed') return clientTask;
  const prefix = `[${clientTask.id}]`;
  const linked = allTasks.filter(x => String(x.title || '').startsWith(prefix));
  if (!linked.length) return clientTask;
  // Prefer a Completed linked task, otherwise pick the newest one (highest ID)
  const completed = linked.filter(x => x.status === 'Completed');
  const pool = completed.length ? completed : linked;
  return pool.sort((a, b) => String(b.id).localeCompare(String(a.id)))[0];
}
function viewOwnerRequests() {
  $('#view').innerHTML = `<div class="card scroll"><h2>Client Requests Inbox</h2>
    <p class="muted">Requests submitted by User accounts. Click any row to inspect, assign to specialists, or send your reply.</p>
    <div id="ownerReqs"></div></div>`;
  live(async () => {
    const d = await api('/api/tasks');
    const reqs = d.tasks.filter(t => String(t.title || '').startsWith('[CLIENT REQUEST]'));
    $('#ownerReqs').innerHTML = reqs.length ? `<table><tr><th>ID</th><th>Request</th><th>Priority</th><th>Status</th><th>Action</th></tr>` +
      reqs.map(t => { const eff = latestForClientTask(t, d.tasks); return `<tr>
        <td><a href="#task=${esc(t.id)}" data-task="${esc(t.id)}">${esc(t.id)}</a></td>
        <td>${esc(String(t.title || '').replace(/^\[CLIENT REQUEST\]\s*/i, ''))}</td>
        <td>${esc(t.priority)}</td>
        <td>${pill(eff.status)}${eff.id !== t.id ? `<div class="muted" style="font-size:0.75rem">via ${esc(eff.id)}</div>` : ``}</td>
        <td>
          <div class="row" style="gap:0.4rem;flex-wrap:wrap">
            <select class="btn small" onchange="if(this.value) window.assignClientTask('${esc(t.id)}', this.value)">
              <option value="">Assign agent…</option>
              <option value="pm">PM Orchestrator</option>
              <option value="iam">IAM Auditor</option>
              <option value="cloud">Cloud Inspector</option>
              <option value="code">Code Hunter</option>
              <option value="vendor">Vendor Evaluator</option>
              <option value="qa">QA Reviewer</option>
              <option value="policy">Policy Writer</option>
              <option value="evidence">Evidence Analyst</option>
            </select>
            <button class="btn small primary" data-task="${esc(t.id)}">Open & Reply</button>
          </div>
        </td>
      </tr>`; }).join('') + `</table>` : '<div class="empty">No client requests yet.</div>';
  }, 6000);
}

/* ---- AUDITOR: READ-ONLY PORTAL ---- */
function viewAuditOverview() {
  $('#view').innerHTML = `<div class="row between"><h2>Auditor Overview</h2><div class="row no-print">
    <a class="btn small" href="/api/export/tasks.csv">Tasks CSV</a>
    <a class="btn small" href="/api/export/findings.csv">Findings CSV</a>
    <button class="btn small" onclick="window.print()">Print / Save PDF</button></div></div>
    <div id="auditStats" class="stats" style="margin:1rem 0"></div>
    <div class="charts">
      <div class="card"><h3>Tasks by status</h3><div class="chart-box"><canvas id="acStatus"></canvas></div></div>
      <div class="card"><h3>Open findings by severity</h3><div class="chart-box"><canvas id="acSev"></canvas></div></div>
    </div>`;
  live(async () => {
    const r = await api('/api/reports/agency?period=week');
    const ob = r.open_findings_by_severity;
    $('#auditStats').innerHTML = [
      ['Audit readiness', r.readiness + '%'],
      ['Tasks completed', r.tasks_completed],
      ['Open critical findings', ob.CRITICAL],
      ['Open medium findings', ob.MEDIUM],
      ['Open low findings', ob.LOW]
    ].map(([k, v]) => `<div class="card"><div class="stat">${esc(v)}</div><div class="label">${esc(k)}</div></div>`).join('');
    chart('acStatus', 'doughnut', STATUSES, [{data: STATUSES.map(s => r.current[s]), backgroundColor: ['#475569', '#38bdf8', '#f87171', '#34d399'], borderWidth: 0}]);
    chart('acSev', 'doughnut', ['Critical', 'Medium', 'Low'], [{data: [ob.CRITICAL, ob.MEDIUM, ob.LOW], backgroundColor: ['#f87171', '#fbbf24', '#34d399'], borderWidth: 0}]);
  }, 15000);
}

function getAuditNotes() {
  try { return JSON.parse(localStorage.getItem('cc_audit_notes') || '{}'); } catch { return {}; }
}
function saveAuditNote(fid, decision, note) {
  const all = getAuditNotes();
  all[fid] = { decision, note, ts: new Date().toISOString().slice(0, 16).replace('T', ' ') };
  localStorage.setItem('cc_audit_notes', JSON.stringify(all));
}
function viewAuditFindings() {
  $('#view').innerHTML = `<div class="card scroll"><h2>Verified Findings & Controls</h2><p class="muted" style="margin-bottom:.75rem">Raw findings and evidence remain read-only. Use Auditor Review to record sign-off decisions and notes.</p><div id="afTable"></div></div>`;
  live(async () => {
    const fd = await api('/api/findings');
    const notes = getAuditNotes();
    $('#afTable').innerHTML = fd.findings.length ? `<table><tr><th>ID</th><th>Severity</th><th>Control</th><th>Finding & Fix</th><th>Agent</th><th>QA</th><th>Status</th><th>Auditor Review</th></tr>` +
      fd.findings.map(f => {
        const n = notes[f.id] || {};
        return `<tr>
          <td><b>${esc(f.id)}</b></td>
          <td class="sev-${esc(f.severity)}">${esc(f.severity)}</td>
          <td>${esc(f.control)}</td>
          <td>${esc(f.description)}<div class="muted">Fix: ${esc(f.recommendation)}</div></td>
          <td>${esc(f.agent_name)}</td>
          <td>${esc(f.qa_status)}</td>
          <td>${esc(f.status)}</td>
          <td style="min-width:190px">
            <select data-an-dec="${esc(f.id)}" style="margin-bottom:4px;width:100%">
              <option value="">Pending review…</option>
              <option value="Verified" ${n.decision === 'Verified' ? 'selected' : ''}>Verified</option>
              <option value="Flagged" ${n.decision === 'Flagged' ? 'selected' : ''}>Flagged</option>
            </select>
            <input data-an-txt="${esc(f.id)}" value="${esc(n.note || '')}" placeholder="Add auditor note…" style="width:100%;margin-bottom:4px"/>
            <button class="btn small" data-an-save="${esc(f.id)}">Save</button>
            ${n.ts ? `<div class="muted" style="font-size:.72rem;margin-top:2px">${esc(n.decision || 'Note')} · ${esc(n.ts)}</div>` : ''}
          </td>
        </tr>`;
      }).join('') + `</table>` : '<div class="empty">No findings logged yet.</div>';
    $('#afTable').querySelectorAll('[data-an-save]').forEach(btn => {
      btn.onclick = () => {
        const fid = btn.dataset.anSave;
        const dec = $(`[data-an-dec="${fid}"]`).value;
        const txt = $(`[data-an-txt="${fid}"]`).value.trim();
        saveAuditNote(fid, dec, txt);
        toast(`Saved review for ${fid}`);
        viewAuditFindings();
      };
    });
  }, 12000);
}

function viewAuditLedger() {
  $('#view').innerHTML = `<div class="card scroll"><h2>Evidence & Task Ledger (Read-Only)</h2><div id="alTable"></div></div>`;
  live(async () => {
    const d = await api('/api/tasks');
    $('#alTable').innerHTML = d.tasks.length ? `<table><tr><th>ID</th><th>Title</th><th>Assigned To</th><th>Priority</th><th>Status</th><th>Completed</th></tr>` +
      d.tasks.map(t => `<tr>
        <td><a href="#task=${esc(t.id)}" data-task="${esc(t.id)}">${esc(t.id)}</a></td>
        <td>${esc(t.title)}</td>
        <td>${esc(t.agent_name)}</td>
        <td>${esc(t.priority)}</td>
        <td>${pill(eff.status)}${eff.id !== t.id ? `<div class="muted" style="font-size:0.75rem">via ${esc(eff.id)}</div>` : ``}</td>
        <td>${esc(fmt(t.completed_at))}</td>
      </tr>`).join('') + `</table>` : '<div class="empty">No tasks in ledger yet.</div>';
  }, 12000);
}

/* ---------------- boot ---------------- */
(async () => {
  try { state.me = await api('/api/me'); startApp(); } catch (_) { showLogin(); }
})();















