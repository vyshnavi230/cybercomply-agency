/**
 * CyberComply bridge: Google Sheet ledger + daily email.  Paste this whole file into
 * the Apps Script editor of your Google Sheet (Extensions > Apps Script), edit CONFIG, then
 * Deploy > New deployment > Web app (Execute as: Me, Who has access: Anyone).
 *
 * The server calls this web app to write tasks/findings to the Sheet and to send email.
 * A time-driven trigger (installDailyTrigger) emails you the daily bulletin even when the server was asleep.
 */
const CONFIG = {
  SECRET: 'CHANGE_ME_LONG_RANDOM_STRING',        // must equal SHEETS_SECRET on the server
  EMAIL_TO: 'you@example.com',                   // where the daily bulletin goes
  SERVER_URL: 'https://your-app.onrender.com',   // your deployed dashboard URL (no trailing slash)
  REPORT_TOKEN: 'CHANGE_ME_REPORT_TOKEN',        // must equal REPORT_TOKEN on the server
  DAILY_HOUR: 8                                  // hour of day (script time zone) for the daily email
};

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  try {
    const body = JSON.parse(e.postData.contents);
    if (body.secret !== CONFIG.SECRET) return json_({ok: false, error: 'unauthorized'});
    if (body.action === 'upsert') return json_(upsert_(body.sheet, body.headers, body.key, body.row));
    if (body.action === 'email') {
      MailApp.sendEmail({to: CONFIG.EMAIL_TO, subject: body.subject, htmlBody: body.html, body: body.text});
      return json_({ok: true});
    }
    return json_({ok: false, error: 'unknown action'});
  } catch (err) {
    return json_({ok: false, error: String(err)});
  }
}

function doGet(e) {
  if (!e.parameter || e.parameter.secret !== CONFIG.SECRET) return json_({ok: false, error: 'unauthorized'});
  if (e.parameter.action === 'read') return json_({ok: true, rows: readRows_(e.parameter.sheet)});
  return json_({ok: true, message: 'CyberComply bridge is running'});
}

/** Spreadsheet formulas can be injected through cell text; neutralise values that start with = + - @ */
function safe_(v) {
  v = (v === null || v === undefined) ? '' : String(v);
  return /^[=+\-@]/.test(v) ? "'" + v : v;
}

function upsert_(sheetName, headers, keyCol, row) {
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sh = ss.getSheetByName(sheetName) || ss.insertSheet(sheetName);
    if (sh.getLastRow() === 0 || sh.getRange(1, 1, 1, headers.length).getValues()[0].join('|') !== headers.join('|')) {
      sh.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight('bold');
      sh.setFrozenRows(1);
    }
    const values = headers.map(function (h) { return safe_(row[h]); });
    const keyIdx = headers.indexOf(keyCol);
    const last = sh.getLastRow();
    let target = -1;
    if (last > 1) {
      const keys = sh.getRange(2, keyIdx + 1, last - 1, 1).getValues();
      for (let i = 0; i < keys.length; i++) { if (String(keys[i][0]) === String(row[keyCol])) { target = i + 2; break; } }
    }
    if (target < 0) target = last + 1;
    sh.getRange(target, 1, 1, headers.length).setNumberFormat('@').setValues([values]);
    return {ok: true, row: target};
  } finally {
    lock.releaseLock();
  }
}

function readRows_(sheetName) {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(sheetName);
  if (!sh || sh.getLastRow() < 2) return [];
  const data = sh.getDataRange().getValues();
  const headers = data[0];
  return data.slice(1).map(function (r) {
    const o = {};
    headers.forEach(function (h, i) { o[h] = String(r[i]).replace(/^'/, ''); });
    return o;
  });
}

/** Run by the daily trigger: fetch the bulletin from the server (retrying while a free host wakes up). */
function sendDailyReport() {
  let subject = 'CyberComply daily status', html = null, text = '';
  for (let attempt = 0; attempt < 4 && !html; attempt++) {
    try {
      const res = UrlFetchApp.fetch(CONFIG.SERVER_URL + '/api/report/daily?format=json&token=' + encodeURIComponent(CONFIG.REPORT_TOKEN),
                                    {muteHttpExceptions: true});
      if (res.getResponseCode() === 200) {
        const d = JSON.parse(res.getContentText());
        subject = d.subject; html = d.html; text = d.text;
      }
    } catch (err) { /* server still waking up */ }
    if (!html) Utilities.sleep(20000);
  }
  if (!html) {                                   // fallback: summarise straight from the ledger
    const rows = readRows_('Ledger');
    const c = {};
    rows.forEach(function (r) { c[r['Status']] = (c[r['Status']] || 0) + 1; });
    subject = 'CyberComply daily status (ledger summary, dashboard was unreachable)';
    text = 'Queued: ' + (c['Queued'] || 0) + ', In Progress: ' + (c['In Progress'] || 0) +
           ', Blocked: ' + (c['Blocked'] || 0) + ', Completed: ' + (c['Completed'] || 0);
    html = '<p>' + text + '</p>';
  }
  MailApp.sendEmail({to: CONFIG.EMAIL_TO, subject: subject, htmlBody: html, body: text});
}

/** Run this ONCE from the editor to schedule the daily email. */
function installDailyTrigger() {
  ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === 'sendDailyReport') ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('sendDailyReport').timeBased().everyDays(1).atHour(CONFIG.DAILY_HOUR).create();
}
