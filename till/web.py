"""The local web UI.

One process, standard library only, no build step, no CDN, no network: the page,
the model and the ledger all live on the same machine. `till serve` opens it.

Endpoints
  GET  /                 the page
  GET  /img/<id>         a receipt image
  POST /api/run          start a reconciliation over a folder
  GET  /api/status       progress + results so far
  POST /api/correct      record a human correction for one field
  GET  /api/export       the ledger as JSON
"""

from __future__ import annotations

import json
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .pipeline import process, read_statement
from .validate import parse_amount

ROOT = Path(__file__).resolve().parent.parent
CORRECTIONS = ROOT / "data" / "corrections.jsonl"

STATE: dict[str, Any] = {
    "state": "idle", "total": 0, "done": 0, "receipts": [], "review_queue": [],
    "ledger": None, "started": None, "seconds": 0.0, "folder": None, "error": None,
}
LOCK = threading.Lock()


def _load_corrections() -> dict[tuple[str, str], Any]:
    out: dict[tuple[str, str], Any] = {}
    if CORRECTIONS.exists():
        for line in CORRECTIONS.read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            out[(row["receipt_id"], row["field"])] = row["value"]
    return out


def _apply_corrections() -> None:
    corrections = _load_corrections()
    if not corrections:
        return
    with LOCK:
        numeric = {"total", "tax", "qty", "unit_price", "line_total"}
        for receipt in STATE["receipts"]:
            for (rid, field), value in corrections.items():
                if rid != receipt["id"]:
                    continue
                key = field.split(".")[-1]
                if key in numeric:
                    parsed = parse_amount(value)
                    if parsed is not None:
                        value = parsed
                if field.startswith("items."):
                    _, idx, key = field.split(".")
                    try:
                        receipt["fields"]["items"][int(idx)][key] = value
                    except (IndexError, KeyError, ValueError):
                        pass
                else:
                    receipt["fields"][field] = value
        for item in STATE["review_queue"]:
            key = (item["receipt_id"], item["field"])
            if key in corrections:
                item["model_value"] = corrections[key]
                item["reason"] = "corrected by you"


def _build_ledger(statement: str, window_days: int = 4) -> None:
    """Reconcile the current receipts against the statement (also called after a correction)."""
    from .match import ReceiptRecord, reconcile
    from .pipeline import read_statement

    lines = read_statement(statement)
    with LOCK:
        receipts = [
            ReceiptRecord(id=r["id"], vendor=r["fields"].get("vendor"), date=r["fields"].get("date"),
                          total=r["fields"].get("total"), currency=r["fields"].get("currency"),
                          path=r["path"])
            for r in STATE["receipts"]
        ]
    ledger = reconcile(receipts, lines, window_days=window_days)
    with LOCK:
        STATE["ledger"] = {
            "summary": ledger.summary(),
            "matches": [{"receipt_id": m.receipt_id, "line_id": m.line_id, "score": m.score,
                         "reasons": m.reasons,
                         "amount": next((l.amount for l in lines if l.id == m.line_id), None),
                         "description": next((l.description for l in lines if l.id == m.line_id), "")}
                        for m in ledger.matches],
            "not_expenses": ledger.not_expenses,
            "unmatched_receipts": ledger.unmatched_receipts,
            "unmatched_lines": ledger.unmatched_lines,
            "duplicates": ledger.duplicates,
        }


def run_folder(folder: str, statement: str | None, window_days: int = 4) -> None:
    paths = sorted(p for p in Path(folder).glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
    with LOCK:
        STATE.update({"state": "running", "total": len(paths), "done": 0, "receipts": [],
                      "review_queue": [], "ledger": None, "started": time.time(),
                      "folder": folder, "error": None})
    try:
        from .model import ModelServer
        from .extract import extract
        from .pipeline import ReceiptResult, review_decision, load_policy
        from .validate import validate
        from .match import ReceiptRecord, reconcile

        policy, iso = load_policy()
        from .risk import load as load_risk
        risk_model = load_risk()
        server = ModelServer().start()
        try:
            for path in paths:
                t0 = time.time()
                ex = extract(server, path)
                val = validate(ex.fields, ex.confidence, ex.raw_text)
                result = ReceiptResult(
                    id=path.stem, path=str(path), fields=val.fields, confidence=ex.confidence,
                    issues=[{"path": i.path, "kind": i.kind, "detail": i.detail} for i in val.issues],
                    arithmetic_ok=val.arithmetic_ok, seconds=round(time.time() - t0, 2),
                )
                with LOCK:
                    STATE["receipts"].append(result.as_dict())
                    STATE["done"] = len(STATE["receipts"])
                    STATE["review_queue"].extend(
                        r.__dict__ for r in review_decision(result, policy, iso, risk_model))
                _apply_corrections()
        finally:
            server.stop()

        if statement:
            STATE["statement"] = statement
            lines = read_statement(statement)
            receipts = [
                ReceiptRecord(id=r["id"], vendor=r["fields"].get("vendor"), date=r["fields"].get("date"),
                              total=r["fields"].get("total"), currency=r["fields"].get("currency"),
                              path=r["path"])
                for r in STATE["receipts"]
            ]
            ledger = reconcile(receipts, lines, window_days=window_days)
            with LOCK:
                STATE["ledger"] = {
                    "summary": ledger.summary(),
                    "matches": [{"receipt_id": m.receipt_id, "line_id": m.line_id, "score": m.score,
                                 "reasons": m.reasons,
                                 "amount": next((l.amount for l in lines if l.id == m.line_id), None),
                                 "description": next((l.description for l in lines if l.id == m.line_id), "")}
                                for m in ledger.matches],
                    "not_expenses": ledger.not_expenses,
                    "unmatched_receipts": ledger.unmatched_receipts,
                    "unmatched_lines": ledger.unmatched_lines,
                    "duplicates": ledger.duplicates,
                }
        with LOCK:
            STATE["state"] = "done"
            STATE["seconds"] = round(time.time() - (STATE["started"] or time.time()), 1)
    except Exception as exc:  # surfaced in the UI instead of dying silently
        with LOCK:
            STATE["state"] = "error"
            STATE["error"] = f"{type(exc).__name__}: {exc}"


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Till — receipts to a reconciled ledger</title>
<style>
  :root{--ink:#14161a;--muted:#6b7280;--line:#e5e7eb;--paper:#fbfaf7;--accent:#0f5c4b;--warn:#b45309;--bad:#b91c1c;--ok:#0f766e}
  *{box-sizing:border-box}
  body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}
  header{padding:28px 32px 18px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap}
  h1{font-family:Georgia,"Times New Roman",serif;font-size:34px;margin:0;letter-spacing:-.5px}
  h1 span{color:var(--accent)}
  .tag{color:var(--muted);margin-top:6px}
  .controls{display:flex;gap:10px;align-items:center}
  button{font:inherit;border:1px solid var(--ink);background:var(--ink);color:#fff;padding:9px 16px;border-radius:8px;cursor:pointer}
  button.ghost{background:transparent;color:var(--ink)}
  button:disabled{opacity:.45;cursor:default}
  main{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:28px;padding:24px 32px 60px}
  @media(max-width:900px){main{grid-template-columns:1fr}}
  h2{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin:0 0 12px}
  .card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px;margin-bottom:14px}
  .card.running{border-color:#c7d2fe;box-shadow:0 0 0 3px #eef2ff}
  .row{display:flex;gap:14px}
  .thumb{width:112px;height:150px;object-fit:cover;border-radius:8px;border:1px solid var(--line);background:#f3f4f6;flex:none}
  .fields{flex:1;min-width:0}
  .vendor{font-weight:600;font-size:16px;margin-bottom:2px}
  .meta{color:var(--muted);font-size:13px}
  .chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
  .chip{font:12px/1 ui-monospace,SFMono-Regular,Menlo,monospace;border:1px solid var(--line);border-radius:999px;padding:5px 9px;background:#fafafa}
  .chip b{font-weight:600}
  .chip.ok{border-color:#cce7e1;background:#f0faf7;color:var(--ok)}
  .chip.review{border-color:#f3d9b1;background:#fff8ed;color:var(--warn)}
  .chip.bad{border-color:#f3c4c4;background:#fdf2f2;color:var(--bad)}
  .bar{height:4px;background:var(--line);border-radius:99px;overflow:hidden;margin-top:10px}
  .bar i{display:block;height:100%;background:var(--accent);transition:width .3s}
  table{width:100%;border-collapse:collapse;font-size:14px}
  th,td{text-align:left;padding:7px 4px;border-bottom:1px solid var(--line);vertical-align:top}
  th{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:500}
  td.num{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap}
  .big{font-family:Georgia,serif;font-size:30px;margin:0}
  .kpi{display:flex;gap:22px;flex-wrap:wrap;margin-bottom:6px}
  .kpi div small{display:block;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}
  .review-item{border-top:1px solid var(--line);padding:10px 0}
  .review-item:first-child{border-top:0}
  .review-item input{font:inherit;padding:5px 8px;border:1px solid var(--line);border-radius:6px;width:130px}
  .review-item .why{color:var(--warn);font-size:12.5px;margin-top:3px}
  .pill{display:inline-block;font-size:11.5px;padding:2px 8px;border-radius:99px;background:#f3f4f6;color:var(--muted)}
  .empty{color:var(--muted);font-size:14px}
  footer{padding:0 32px 40px;color:var(--muted);font-size:12.5px}
  code{font-family:ui-monospace,Menlo,monospace;font-size:12.5px;background:#f3f4f6;padding:1px 5px;border-radius:4px}
</style>
</head>
<body>
<header>
  <div>
    <h1>Till<span>.</span></h1>
    <div class="tag">Receipt photos in, a reconciled ledger out. The model runs on this machine; nothing is uploaded.</div>
  </div>
  <div class="controls">
    <button id="run">Reconcile the demo folder</button>
    <button id="export" class="ghost" disabled>Export ledger</button>
  </div>
</header>
<main>
  <section>
    <h2>Receipts</h2>
    <div id="receipts"><div class="empty">No run yet. Press “Reconcile the demo folder”.</div></div>
  </section>
  <section>
    <h2>Ledger</h2>
    <div class="card" id="ledger"><div class="empty">Waiting for receipts.</div></div>
    <h2 style="margin-top:22px">Review queue</h2>
    <div class="card" id="review"><div class="empty">Nothing to review.</div></div>
  </section>
</main>
<footer>
  Model: VisionPsy2-850M (Q4_K_M) via llama.cpp, on this device. Confidence is calibrated; fields below the
  auto-accept threshold are listed for review instead of being trusted. <span id="stats"></span>
</footer>
<script>
const $ = s => document.querySelector(s);
let poll = null;

function chip(label, value, cls){ return `<span class="chip ${cls}">${label} <b>${value ?? '—'}</b></span>`; }
function confClass(score){ return score == null ? 'review' : (score >= 0.9 ? 'ok' : (score >= 0.6 ? 'review' : 'bad')); }

function renderReceipts(s){
  const box = $('#receipts');
  if(!s.receipts.length){ box.innerHTML = '<div class="empty">No run yet.</div>'; return; }
  box.innerHTML = s.receipts.map(r => {
    const f = r.fields || {};
    const conf = r.confidence || {};
    const issues = new Set((r.issues||[]).map(i=>i.path));
    const flags = [];
    if(issues.has('total')) flags.push('total');
    const cls = k => issues.has(k) ? 'bad' : confClass(conf[k]);
    return `<div class="card">
      <div class="row">
        <img class="thumb" src="/img/${encodeURIComponent(r.id)}" alt="">
        <div class="fields">
          <div class="vendor">${f.vendor ?? '<i>vendor not read</i>'}</div>
          <div class="meta">${f.date ?? 'date ?'} · ${f.currency ?? 'currency ?'} · ${(f.items||[]).length} line items</div>
          <div class="chips">
            ${chip('total', f.total, cls('total'))}
            ${chip('tax', f.tax, cls('tax'))}
            ${chip('items', (f.items||[]).length, 'ok')}
            ${r.arithmetic_ok ? '<span class="chip ok">arithmetic checks</span>' : '<span class="chip review">arithmetic flagged</span>'}
          </div>
          <div class="bar"><i style="width:${Math.min(100, (conf.total ?? 0)*100)}%"></i></div>
          <div class="meta" style="margin-top:6px">${r.seconds}s on this device</div>
        </div>
      </div>
    </div>`;
  }).join('');
}

function renderLedger(s){
  const l = s.ledger;
  if(!l){ $('#ledger').innerHTML = `<div class="empty">${s.state==='running' ? 'Reconciling…' : 'Waiting for receipts.'}</div>`; return; }
  const sum = l.summary;
  $('#ledger').innerHTML = `
    <div class="kpi">
      <div><small>Matched</small><p class="big">${sum.matched}</p></div>
      <div><small>No receipt</small><p class="big">${sum.unmatched_lines}</p></div>
      <div><small>No statement line</small><p class="big">${sum.unmatched_receipts}</p></div>
      <div><small>Duplicates</small><p class="big">${sum.duplicates}</p></div>
      <div><small>Not a purchase</small><p class="big">${sum.not_expenses ?? 0}</p></div>
    </div>
    <table>
      <tr><th>Receipt</th><th>Statement line</th><th style="text-align:right">Amount</th><th>Why it matched</th></tr>
      ${l.matches.map(m => `<tr><td>${m.receipt_id}</td>
        <td class="meta">${m.line_id} · ${(m.description||'').slice(0,22)}</td>
        <td class="num" style="text-align:right">${m.amount == null ? '' : m.amount.toFixed(2)}</td>
        <td class="meta">amount ${m.reasons.amount.toFixed(2)} · date ${m.reasons.date.toFixed(2)} · vendor ${m.reasons.vendor.toFixed(2)}</td></tr>`).join('')}
    </table>
    ${l.unmatched_lines.length ? `<p class="meta" style="margin-top:12px">Statement lines with no receipt:
      ${l.unmatched_lines.map(u => `<span class="pill">${u[0]}</span>`).join(' ')}</p>` : ''}
    ${l.unmatched_receipts.length ? `<p class="meta" style="margin-top:6px">Receipts with no statement line:
      ${l.unmatched_receipts.map(u => `<span class="pill">${u[0]}</span>`).join(' ')}</p>` : ''}
    <p class="meta" style="margin-top:10px">Receipts total ${sum.receipt_total} vs matched ${sum.matched_total} —
      ${sum.balanced ? '<b>balances</b>' : '<b>does not balance</b>'}</p>`;
}

function renderReview(s){
  const q = s.review_queue || [];
  if(!q.length){ $('#review').innerHTML = '<div class="empty">Nothing to review.</div>'; return; }
  $('#review').innerHTML = q.slice(0,40).map((item, i) => `
    <div class="review-item">
      <div><b>${item.field}</b> <span class="pill">${item.receipt_id}</span></div>
      <div class="meta">model said <code>${item.model_value ?? '—'}</code></div>
      <div class="why">${item.reason}</div>
      <div style="margin-top:6px"><input id="fix-${i}" placeholder="correct value"> <button class="ghost" onclick="correct('${item.receipt_id}','${item.field}',${i})">Save</button></div>
    </div>`).join('');
}

async function correct(receipt_id, field, i){
  const el = document.getElementById('fix-'+i);
  const value = el.value.trim(); if(!value) return;
  await fetch('/api/correct', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({receipt_id, field, value})});
  refresh();
}

async function refresh(){
  const s = await (await fetch('/api/status')).json();
  renderReceipts(s); renderLedger(s); renderReview(s);
  $('#export').disabled = !s.ledger;
  $('#run').disabled = s.state === 'running';
  $('#stats').textContent = s.state === 'running'
    ? `Processing ${s.done}/${s.total}…`
    : (s.state === 'done' ? `${s.done} receipts in ${s.seconds}s.` : (s.error || ''));
  if(s.state === 'running' && !poll) poll = setInterval(refresh, 1500);
  if(s.state !== 'running' && poll){ clearInterval(poll); poll = null; }
}

$('#run').onclick = async () => {
  $('#run').disabled = true;
  await fetch('/api/run', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
  refresh();
};
$('#export').onclick = () => { window.location = '/api/export'; };
refresh();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "Till/0.1"

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: Any, code: int = 200) -> None:
        self._send(code, json.dumps(payload).encode(), "application/json")

    def log_message(self, *args: Any) -> None:  # quiet
        pass

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/":
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            return
        if path == "/api/status":
            with LOCK:
                self._json(STATE)
            return
        if path == "/api/export":
            with LOCK:
                self._send(200, json.dumps(STATE, indent=1).encode(), "application/json")
            return
        if path.startswith("/img/"):
            rid = unquote(path[len("/img/"):])
            with LOCK:
                match = next((r for r in STATE["receipts"] if r["id"] == rid), None)
            if not match:
                self._send(404, b"not found", "text/plain")
                return
            file = Path(match["path"])
            if not file.exists():
                self._send(404, b"missing", "text/plain")
                return
            ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            self._send(200, file.read_bytes(), ctype)
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        if path == "/api/run":
            folder = payload.get("folder") or str(ROOT / "data" / "demo" / "receipts")
            statement = payload.get("statement") or str(ROOT / "data" / "demo" / "statement.csv")
            threading.Thread(target=run_folder, args=(folder, statement), daemon=True).start()
            self._json({"started": True})
            return
        if path == "/api/correct":
            CORRECTIONS.parent.mkdir(parents=True, exist_ok=True)
            with open(CORRECTIONS, "a") as fh:
                fh.write(json.dumps({"receipt_id": payload["receipt_id"], "field": payload["field"],
                                     "value": payload["value"], "at": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")
            _apply_corrections()
            if STATE.get("statement"):
                _build_ledger(STATE["statement"])
            self._json({"saved": True})
            return
        self._send(404, b"not found", "text/plain")


def serve(port: int = 8000, folder: str | None = None, statement: str | None = None) -> None:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Till is running at http://127.0.0.1:{port}  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
