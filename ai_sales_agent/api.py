"""REST API + web demo UI, built on the stdlib ``http.server``.

Routes
------
GET  /                         demo dashboard (HTML)
GET  /health                   liveness probe
GET  /api/leads                list leads (optional ?stage=)
POST /api/leads                ingest a lead -> 201 with score + ICP match
GET  /api/leads/{id}           one lead with score
POST /api/leads/{id}/stage     {"stage": "qualified"}
POST /api/score                score an ad-hoc lead payload (not stored)
POST /api/sequences/generate   {"lead": {...}, "variant": "A"} -> steps + schedule
POST /api/replies/classify     {"text": "..."} -> intent + next action
GET  /api/meetings/slots?date=YYYY-MM-DD
POST /api/meetings             book a meeting (conflict-checked)
GET  /api/analytics            dashboard aggregates
"""
from __future__ import annotations

import hmac
import json
import logging
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .analytics import dashboard
from .booking import book_meeting, generate_slots
from .classifier import classify_reply
from .config import Config
from .demo_data import demo_leads
from .experiments import VariantStats, compare_variants
from .ingestion import ingest_csv, ingest_rows, merge_leads
from .errors import SalesAgentError, ValidationError
from .models import Lead, Meeting
from .pipeline import transition
from .scheduler import schedule_sequence
from .scoring import match_icp, score_lead
from .sequences import generate_sequence
from .store import Store

logger = logging.getLogger("ai_sales_agent.api")
MAX_BODY_BYTES = 1_000_000
_SERVER_MANAGED = {"id", "created_at", "stage", "stage_history"}

DEMO_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Sales Agent — Demo</title>
<style>
 body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:880px;padding:0 1rem;
      background:#0f172a;color:#e2e8f0} h1{font-size:1.6rem} .card{background:#1e293b;
      border-radius:12px;padding:1rem 1.25rem;margin:1rem 0} table{width:100%;
      border-collapse:collapse} td,th{padding:.45rem .5rem;border-bottom:1px solid #334155;
      text-align:left} .grade{font-weight:700;color:#38bdf8} button{background:#0284c7;
      color:#fff;border:0;border-radius:8px;padding:.55rem 1rem;cursor:pointer}
 textarea{width:100%;min-height:64px;border-radius:8px;padding:.5rem} pre{white-space:pre-wrap}
 .muted{color:#94a3b8;font-size:.9rem}
</style></head><body>
<h1>🤖 AI Sales Agent <span class="muted">demo dashboard (fictional data)</span></h1>
<div class="card"><h2>Pipeline analytics</h2><div id="analytics">Loading…</div></div>
<div class="card"><h2>Leads, ranked by score</h2><div id="leads">Loading…</div></div>
<div class="card"><h2>Classify a reply</h2>
<textarea id="reply">Sounds good, let's book a demo next week.</textarea>
<p><button onclick="classify()">Classify</button></p><pre id="result"></pre></div>
<script>
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opts={}){
  const key=sessionStorage.getItem('salesApiKey');
  opts.headers={...(opts.headers||{}),...(key?{'X-API-Key':key}:{})};
  let r=await fetch(path,opts);
  if(r.status===401){const entered=prompt('API key required');if(entered){sessionStorage.setItem('salesApiKey',entered);return api(path,opts);}}
  return r;
}
async function load(){
  const a=await (await api('/api/analytics')).json();
  document.getElementById('analytics').textContent=
    `${a.total_leads} leads · avg score ${a.average_score} · `+
    `grades ${JSON.stringify(a.grade_distribution)} · meetings ${a.meetings_booked}`;
  const leads=await (await api('/api/leads')).json();
  document.getElementById('leads').innerHTML='<table><tr><th>Name</th><th>Company</th>'+
   '<th>Stage</th><th>Score</th><th>Grade</th></tr>'+leads.map(l=>
   `<tr><td>${esc(l.name)}</td><td>${esc(l.company)}</td><td>${esc(l.stage)}</td>`+
   `<td>${l.score.total}</td><td class="grade">${esc(l.score.grade)}</td></tr>`).join('')+'</table>';
}
async function classify(){
  const r=await api('/api/replies/classify',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({text:document.getElementById('reply').value})});
  document.getElementById('result').textContent=JSON.stringify(await r.json(),null,2);
}
load();
</script></body></html>"""


def _lead_view(lead: Lead) -> dict:
    view = lead.to_dict()
    view["score"] = score_lead(lead).to_dict()
    view["icp_match"] = match_icp(lead).to_dict()
    return view


OPENAPI = {"openapi": "3.0.0", "info": {"title": "AI Sales Agent API", "version": "1.0.0"},
 "paths": {"/api/leads": {"get": {"summary": "List/search leads (?q=&stage=&limit=&offset=)"},
           "post": {"summary": "Ingest one lead"}},
  "/api/leads/ingest": {"post": {"summary": "Bulk ingest rows/CSV with dedupe report"}},
  "/api/score": {"post": {"summary": "Score an ad-hoc lead"}},
  "/api/sequences/generate": {"post": {"summary": "Generate outreach sequence + schedule"}},
  "/api/replies/classify": {"post": {"summary": "Classify a prospect reply"}},
  "/api/experiments/compare": {"post": {"summary": "A/B variant significance test"}},
  "/api/meetings": {"post": {"summary": "Book a conflict-checked meeting"}},
  "/api/meetings/slots": {"get": {"summary": "Free slots for ?date=YYYY-MM-DD"}},
  "/api/analytics": {"get": {"summary": "Dashboard analytics"}},
  "/api/leads/{id}": {"get": {"summary": "One lead with score"}},
  "/api/leads/{id}/stage": {"post": {"summary": "Advance pipeline stage (guarded)"}},
  "/health": {"get": {"summary": "Liveness probe"}}}}


def make_handler(store: Store, api_key: str = "", business_hours: tuple[int, int] = (9, 17)):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # route through logging
            logger.info("%s - %s", self.address_string(), fmt % args)

        # -- helpers ---------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError as exc:
                raise ValidationError("invalid Content-Length header") from exc
            if length < 0 or length > MAX_BODY_BYTES:
                raise ValidationError(f"request body must be at most {MAX_BODY_BYTES} bytes")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw or b"{}")
            except json.JSONDecodeError as exc:
                raise ValidationError(f"request body is not valid JSON: {exc}") from exc
            if not isinstance(data, dict):
                raise ValidationError("request body must be a JSON object")
            return data

        # -- routing ---------------------------------------------------
        def _authorised(self, path: str) -> bool:
            return (not api_key or not path.startswith("/api/")
                    or hmac.compare_digest(self.headers.get("X-API-Key") or "", api_key))

        def do_GET(self):  # noqa: N802 (stdlib naming)
            try:
                if not self._authorised(urlparse(self.path).path):
                    return self._json(401, {"error": "missing or invalid X-API-Key"})
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path == "/":
                    self._send(200, DEMO_HTML.encode(), "text/html; charset=utf-8")
                elif parsed.path == "/api/openapi.json":
                    self._json(200, OPENAPI)
                elif parsed.path == "/health":
                    self._json(200, {"status": "ok", "service": "ai-sales-agent"})
                elif parsed.path == "/api/leads":
                    stage = query.get("stage", [None])[0]
                    leads = sorted(store.list_leads(stage),
                                   key=lambda l: -score_lead(l).total)
                    query_text = query.get("q", [""])[0].lower()
                    if query_text:
                        leads = [l for l in leads if query_text in
                                 f"{l.name} {l.company} {l.email} {l.industry}".lower()]
                    offset = max(int(query.get("offset", ["0"])[0]), 0)
                    limit = min(max(int(query.get("limit", ["100"])[0]), 1), 500)
                    self._json(200, [_lead_view(l) for l in leads[offset:offset + limit]])
                elif parsed.path.startswith("/api/leads/"):
                    self._json(200, _lead_view(store.get_lead(parsed.path.split("/")[-1])))
                elif parsed.path == "/api/meetings/slots":
                    raw = query.get("date", [""])[0]
                    try:
                        day = date.fromisoformat(raw)
                    except ValueError as exc:
                        raise ValidationError("query param date=YYYY-MM-DD is required") from exc
                    self._json(200, {"date": raw, "slots": generate_slots(
                        day, start_hour=business_hours[0], end_hour=business_hours[1],
                        existing=store.list_meetings())})
                elif parsed.path == "/api/analytics":
                    self._json(200, dashboard(store.list_leads(), store.list_meetings()))
                else:
                    self._json(404, {"error": f"no route for GET {parsed.path}"})
            except SalesAgentError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (ValueError, TypeError) as exc:
                self._json(422, {"error": str(exc)})
            except Exception:  # never drop the connection on a bug
                logger.exception("unhandled API error")
                self._json(500, {"error": "internal server error"})

        def do_POST(self):  # noqa: N802
            try:
                if not self._authorised(urlparse(self.path).path):
                    return self._json(401, {"error": "missing or invalid X-API-Key"})
                path = urlparse(self.path).path
                body = self._body()
                if path == "/api/leads/ingest":
                    if "csv" in body and "rows" in body:
                        raise ValidationError("send either 'csv' or 'rows', not both")
                    report = (ingest_csv(body["csv"]) if "csv" in body
                              else ingest_rows(body.get("rows") or []))
                    stored = 0
                    for lead in report.accepted:
                        existing = store.find_lead_by_email(lead.email)
                        if existing is None:
                            store.add_lead(lead); stored += 1
                        else:  # merge signals into the stored record
                            store.update_lead(merge_leads(existing, lead))
                            report.merged += 1
                    result = report.summary(); result["stored"] = stored
                    self._json(201, result)
                elif path == "/api/experiments/compare":
                    sides = []
                    for key in ("a", "b"):
                        side = body.get(key)
                        if not isinstance(side, dict):
                            raise ValidationError(f"'{key}' must be an object")
                        unknown = set(side) - {"variant", "sent", "replies", "meetings"}
                        if unknown:
                            raise ValidationError(f"unknown experiment fields: {sorted(unknown)}")
                        sides.append(VariantStats(**side))
                    self._json(200, compare_variants(*sides))
                elif path == "/api/leads":
                    managed = _SERVER_MANAGED & set(body)
                    if managed:
                        raise ValidationError(
                            f"server-managed fields cannot be set: {sorted(managed)}")
                    lead = store.add_lead(Lead.from_dict(body))
                    self._json(201, _lead_view(lead))
                elif path.startswith("/api/leads/") and path.endswith("/stage"):
                    lead = store.get_lead(path.split("/")[-2])
                    transition(lead, body.get("stage", ""), body.get("note", ""))
                    self._json(200, _lead_view(store.update_lead(lead)))
                elif path == "/api/score":
                    lead = Lead.from_dict(
                        {k: v for k, v in body.items() if k not in _SERVER_MANAGED})
                    self._json(200, {"score": score_lead(lead).to_dict(),
                                     "icp_match": match_icp(lead).to_dict()})
                elif path == "/api/sequences/generate":
                    raw_lead = body.get("lead") or {}
                    if not isinstance(raw_lead, dict):
                        raise ValidationError("'lead' must be an object")
                    lead = Lead.from_dict(
                        {k: v for k, v in raw_lead.items() if k not in _SERVER_MANAGED})
                    steps = generate_sequence(
                        lead, sender_name=body.get("sender_name", "Alex"),
                        variant=body.get("variant", "A"))
                    self._json(200, {
                        "steps": [s.to_dict() for s in steps],
                        "schedule": [f.to_dict() for f in schedule_sequence(lead, steps)],
                    })
                elif path == "/api/replies/classify":
                    self._json(200, classify_reply(body.get("text", "")).to_dict())
                elif path == "/api/meetings":
                    managed = {"id", "status"} & set(body)
                    if managed:
                        raise ValidationError(
                            f"server-managed fields cannot be set: {sorted(managed)}")
                    meeting = book_meeting(Meeting.from_dict(body), store.list_meetings(),
                                           business_hours[0], business_hours[1])
                    self._json(201, store.add_meeting(meeting).to_dict())
                else:
                    self._json(404, {"error": f"no route for POST {path}"})
            except SalesAgentError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (ValueError, TypeError) as exc:
                self._json(422, {"error": str(exc)})
            except Exception:  # never drop the connection on a bug
                logger.exception("unhandled API error")
                self._json(500, {"error": "internal server error"})

    return Handler


def create_server(config: Config | None = None, store: Store | None = None,
                  seed_demo: bool = False) -> ThreadingHTTPServer:
    config = config or Config.from_env()
    store = store or Store(config.database_path)
    if seed_demo and not store.list_leads():
        for lead in demo_leads():
            store.add_lead(lead)
    return ThreadingHTTPServer((config.host, config.port),
                               make_handler(store, config.api_key,
                                            (config.business_start_hour,
                                             config.business_end_hour)))


def serve(config: Config | None = None, seed_demo: bool = True) -> None:  # pragma: no cover
    config = config or Config.from_env()
    server = create_server(config, seed_demo=seed_demo)
    logger.info("AI Sales Agent listening on http://%s:%s", config.host, config.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
