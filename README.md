# 🤖 AI Sales Agent

**An autonomous sales / business-development agent platform — lead ingestion,
explainable scoring, ICP matching, multi-channel outreach sequences, CRM
pipeline, reply classification, meeting booking and experiment analytics —
in pure Python, with zero dependencies.**

Every score is auditable, every
state transition is guarded, every experiment verdict is statistically
defensible, and the whole platform runs anywhere Python 3.10+ runs — no
API keys, no database server, no `pip install` required.

> **Honest positioning:** this is a complete, production-shaped reference
> platform, not a hosted SaaS and not a wrapper around an LLM API. The
> "AI" is deterministic and explainable by design — rules, scoring models
> and statistics you can inspect, test and trust — with clean seams where
> an LLM provider can be plugged in. Demo data is fictional and labelled.

---

## The problem

Sales teams drown in unqualified leads and manual follow-up. The tools that
promise to fix it are either black-box scores nobody trusts, or sprawling
SaaS suites that take weeks to adopt. AI Sales Agent takes the opposite
approach: the full autonomous-BD loop — **ingest → score → match → outreach
→ classify replies → book meetings → measure** — as a transparent,
self-hostable engine a developer can read end-to-end in an afternoon.

## Features

| Area | What it does |
|---|---|
| 📥 Lead ingestion | CSV/JSON bulk import with vendor field-alias normalisation, per-row validation report, email de-duplication that **merges** engagement signals instead of dropping them |
| 🎯 Lead scoring | 0–100 explainable score: 60 pts firmographic (industry, size, seniority, geography, tech/funding) + 40 pts engagement with diminishing-return caps; A–D grades; every point attributed to a named signal |
| 🧩 ICP matching | Criterion-by-criterion fit % with matched/missed lists and hard disqualifiers (e.g. excluded industries) |
| ✉️ Outreach sequences | 4-step email + LinkedIn cadence, industry-specific pain points, personalisation tokens (unknown tokens are an error, never shipped to a prospect), A/B subject variants |
| 🗓️ Follow-up scheduler | Business-day scheduling (weekends skipped), due/overdue classification |
| 🔀 CRM pipeline | 8 stages (`new → … → won/lost`) with guarded transitions, full stage history, funnel conversion analytics |
| 💬 Reply classification | Intent detection (interested, price/timing objection, referral, out-of-office, unsubscribe…) with compliance-first rule ordering, confidence, sentiment and a recommended next action |
| 📅 Meeting booking | Business-hours slot generation, conflict detection, weekend rejection, cancellation |
| 🧪 A/B experiments | Two-proportion z-test on reply rates; refuses to declare a winner on underpowered samples (<30 sends/variant) |
| 📊 Analytics | Grade distribution, stage funnel, industry mix, reply intents, reply/meeting rates, hot-lead list |
| 🌐 REST API + demo UI | Stdlib `http.server`, optional `X-API-Key` auth, search + pagination, OpenAPI document at `/api/openapi.json`, live dashboard at `/` |
| 💾 Persistence | SQLite store (thread-safe) with JSON import/export round-trip |
| 🖥️ CLI | `demo`, `score`, `classify`, `serve`, `import`, `export` |

## Architecture

```mermaid
flowchart LR
    subgraph Ingest
        CSV[CSV / JSON / API] --> ING[ingestion<br/>aliases · validate · dedupe-merge]
    end
    ING --> SCORE[scoring + ICP match<br/>explainable breakdown]
    SCORE --> SEQ[sequences<br/>email + LinkedIn · A/B]
    SEQ --> SCHED[scheduler<br/>business days]
    SCHED --> PIPE[pipeline<br/>guarded stages]
    PIPE --> CLS[reply classifier<br/>intent + next action]
    CLS --> BOOK[booking<br/>slots · conflicts]
    BOOK --> AN[analytics + experiments<br/>funnel · z-test]
    SCORE & PIPE & AN --> STORE[(SQLite / JSON)]
    STORE --> API[REST API + demo UI + CLI]
```

Clean package layout — domain logic is framework-free and independently
testable; API and CLI are thin adapters:

```
ai_sales_agent/
├── models.py       Lead, ICP, Meeting, SequenceStep (validated dataclasses)
├── ingestion.py    CSV/JSON bulk import, alias mapping, dedupe-merge
├── scoring.py      Explainable lead scoring + ICP matching
├── sequences.py    Outreach generation, personalisation tokens
├── scheduler.py    Business-day follow-up scheduling
├── pipeline.py     CRM stages, guarded transitions, funnel
├── classifier.py   Reply intent classification
├── booking.py      Slot generation, conflict-checked booking
├── experiments.py  A/B significance testing with sample guardrails
├── analytics.py    Dashboard aggregates
├── store.py        SQLite persistence + JSON import/export
├── api.py          REST API + demo dashboard (stdlib http.server)
├── cli.py          Command-line interface
├── config.py       Env-based config + logging
└── errors.py       Typed errors mapped to HTTP status codes
tests/              95 tests (unittest, zero installs)
examples/           Runnable demo + labelled fictional sample data
```

## Quickstart

```bash
git clone https://github.com/arun23133/ai-sales-agent.git && cd ai-sales-agent

# 1. End-to-end demo on fictional data (no install needed)
python3 -m ai_sales_agent demo

# 2. Score your own leads from JSON
python3 -m ai_sales_agent score examples/sample_leads.json

# 3. Classify a prospect reply
python3 -m ai_sales_agent classify "Sounds good, let's book a demo"

# 4. Start the REST API + demo dashboard
python3 -m ai_sales_agent serve            # http://127.0.0.1:8765
```

Real output from the demo (fictional companies):

```
AI Sales Agent — demo run (fictional data)

Lead            Company                  Score  Grade  ICP%
Priya Sharma    PayNest (demo)              86  A      100
Sofia Rossi     ChainLedger (demo)          82  A      100
Marcus Lee      CloudCart (demo)            60  B      100
Tom Becker      OldMill (demo)              15  D      0

Reply classification:
  "Sounds good, let's book a demo next week."
    -> interested (confidence 0.95, next: book_meeting)
  'Please unsubscribe me.'
    -> unsubscribe (confidence 0.75, next: suppress_contact)
```

Docker:

```bash
docker build -t ai-sales-agent .
docker run -p 8765:8765 ai-sales-agent
```

## API reference

Base URL `http://127.0.0.1:8765`. Set `SALES_AGENT_API_KEY` to require an
`X-API-Key` header on `/api/*`. Machine-readable spec: `GET /api/openapi.json`.

| Method | Route | Description |
|---|---|---|
| GET | `/` | Demo dashboard |
| GET | `/health` | Liveness probe |
| GET | `/api/leads?q=&stage=&limit=&offset=` | Search/list leads, hottest first, with score + ICP match |
| POST | `/api/leads` | Ingest one lead → `201` |
| POST | `/api/leads/ingest` | Bulk ingest `{"rows": [...]}` or `{"csv": "..."}` with dedupe report |
| GET | `/api/leads/{id}` | One lead with score |
| POST | `/api/leads/{id}/stage` | Advance pipeline stage (guarded) |
| POST | `/api/score` | Score an ad-hoc lead (not stored) |
| POST | `/api/sequences/generate` | Outreach steps + follow-up schedule |
| POST | `/api/replies/classify` | Reply intent + next action |
| POST | `/api/experiments/compare` | A/B reply-rate significance test |
| GET | `/api/meetings/slots?date=YYYY-MM-DD` | Free meeting slots |
| POST | `/api/meetings` | Book a meeting (conflict-checked, `409` on clash) |
| GET | `/api/analytics` | Dashboard aggregates |

```bash
curl -X POST localhost:8765/api/leads -H 'Content-Type: application/json' -d '{
  "name": "Ananya Rao", "email": "ananya@newco.example",
  "company": "NewCo", "title": "VP of Sales",
  "industry": "fintech", "company_size": 240, "replies": 1}'
# → 201 with score breakdown, grade and ICP match
```

Errors are consistent JSON: `{"error": "..."}` with `401/404/409/422`
statuses from the typed error hierarchy.

## Library usage

```python
from ai_sales_agent import Lead, score_lead, generate_sequence, classify_reply

lead = Lead(name="Priya Sharma", email="priya@paynest.example",
            company="PayNest", title="VP of Sales",
            industry="fintech", company_size=240, replies=1)
print(score_lead(lead).total, score_lead(lead).grade)      # explainable score
print(generate_sequence(lead, sender_name="Arun")[0].subject)
print(classify_reply("No budget this quarter").intent)     # objection_price
```

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `SALES_AGENT_HOST` / `SALES_AGENT_PORT` | `127.0.0.1` / `8765` | API bind |
| `SALES_AGENT_DB` | `ai_sales_agent.db` | SQLite path |
| `SALES_AGENT_API_KEY` | *(unset = open, local dev)* | Require `X-API-Key` |
| `SALES_AGENT_LOG_LEVEL` | `INFO` | Logging verbosity |
| `SALES_AGENT_BUSINESS_START_HOUR` / `SALES_AGENT_BUSINESS_END_HOUR` | `9` / `17` | Meeting window (UTC) |

CLI flags (`--host/--port/--db`) override the environment; the API key is
read from the environment only. If a key is set, the demo dashboard prompts
for it once and keeps it in `sessionStorage`. Request bodies are capped at
1 MB; bulk ingest at 10,000 rows.

## Testing

```bash
python3 -m unittest discover -s tests -v   # 95 tests, all passing
```

Coverage spans scoring boundaries, ICP disqualifiers, ingestion
dedupe/merge, sequence personalisation, pipeline guards, scheduler
weekend logic, classifier rule ordering, booking conflicts, experiment
statistics, store round-trips and live HTTP API behaviour. CI runs the
suite plus a demo smoke test on Python 3.10–3.12 (GitHub Actions).

## Design principles

1. **Explainable over magical** — every score, classification and
   experiment verdict carries its reasons.
2. **Zero dependencies** — stdlib only; clone and run, audit everything.
3. **Guardrails by default** — invalid transitions, unknown template
   tokens, double-bookings and underpowered A/B verdicts are refused,
   not silently allowed.
4. **Honest demo data** — fictional companies, `.example` emails, no
   invented metrics or users anywhere in this repo.

## Limitations (honest)

- No email/LinkedIn sending, no CRM sync and no LLM calls: sequences are
  generated drafts for a human or another system to send.
- Scoring/classification are transparent heuristics, not trained models;
  substring keyword rules can misfire on unusual phrasing.
- Meeting hours are UTC; there is no per-user timezone or calendar sync.
- Single shared API key, no per-user auth/tenancy. Put a reverse proxy with
  TLS in front before exposing it beyond localhost.
- SQLite store suits a single process; it is not a multi-writer database.

## Roadmap

- [ ] LLM provider seam for sequence drafting (bring-your-own key), keeping
      the deterministic engine as fallback
- [ ] CRM sync adapters (HubSpot / Salesforce / Pipedrive)
- [ ] Webhook events for stage changes, replies and bookings
- [ ] Multi-workspace tenancy + role-based API keys
- [ ] Calendar integration (Google/Microsoft) for real availability

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Zero-dependency rule applies.

## License

[MIT](LICENSE) © 2026 Arun Patil
