"""Command-line interface: ``python -m ai_sales_agent <command>``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .analytics import dashboard
from .api import serve
from .classifier import classify_reply
from .config import Config, configure_logging
from .demo_data import DEMO_REPLIES, demo_leads
from .errors import SalesAgentError
from .models import Lead
from .scheduler import schedule_sequence
from .scoring import match_icp, rank_leads, score_lead
from .sequences import generate_sequence
from .store import Store


def _print(payload) -> None:
    print(json.dumps(payload, indent=2))


def cmd_demo(_args) -> int:
    leads = demo_leads()
    print("AI Sales Agent — demo run (fictional data)\n")
    print(f"{'Lead':<16}{'Company':<24}{'Score':>6}  Grade  ICP%")
    by_id = {lead.id: lead for lead in leads}
    for result in rank_leads(leads):
        lead = by_id[result.lead_id]
        print(f"{lead.name:<16}{lead.company:<24}{result.total:>6}  "
              f"{result.grade:<5}  {match_icp(lead).match_percent}")
    top = max(leads, key=lambda l: score_lead(l).total)
    steps = generate_sequence(top, sender_name="Arun")
    print(f"\nOutreach sequence for {top.name} ({top.company}):")
    for follow_up, step in zip(schedule_sequence(top, steps), steps):
        label = step.subject or "(LinkedIn message)"
        print(f"  {follow_up.due_date}  [{step.channel:<8}] {label}")
    print("\nReply classification:")
    for reply in DEMO_REPLIES:
        result = classify_reply(reply)
        print(f"  {reply!r}\n    -> {result.intent} "
              f"(confidence {result.confidence}, next: {result.next_action})")
    print("\nAnalytics:")
    _print(dashboard(leads, replies=DEMO_REPLIES))
    return 0


def cmd_score(args) -> int:
    payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("leads"), list):
        items = payload["leads"]
    elif isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = [payload]
    else:
        raise ValueError("score file must contain a lead object or a list of leads")
    _print([{"lead": lead.name, "score": score_lead(lead).to_dict(),
             "icp_match": match_icp(lead).to_dict()}
            for lead in (Lead.from_dict(item) for item in items)])
    return 0


def cmd_classify(args) -> int:
    _print(classify_reply(args.text).to_dict())
    return 0


def cmd_serve(args) -> int:  # pragma: no cover - long-running server
    # Env config (incl. SALES_AGENT_API_KEY) applies; flags override it.
    config = Config.from_env().with_overrides(
        host=args.host, port=args.port, database_path=args.db)
    configure_logging(config.log_level)
    print(f"AI Sales Agent demo UI: http://{config.host}:{config.port}  (Ctrl+C to stop)")
    serve(config, seed_demo=not args.no_demo)
    return 0


def cmd_import(args) -> int:
    store = Store(args.db)
    try:
        _print(store.import_json(args.file))
    finally:
        store.close()
    return 0


def cmd_export(args) -> int:
    store = Store(args.db)
    try:
        print(f"exported to {store.export_json(args.file)}")
    finally:
        store.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-sales-agent",
        description="Autonomous AI sales / business-development agent platform.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="run the end-to-end demo on fictional data")
    score = sub.add_parser("score", help="score leads from a JSON file")
    score.add_argument("file")
    classify = sub.add_parser("classify", help="classify a prospect reply")
    classify.add_argument("text")
    serve_cmd = sub.add_parser("serve", help="start the REST API + demo UI")
    serve_cmd.add_argument("--host", default=None, help="default: SALES_AGENT_HOST or 127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=None, help="default: SALES_AGENT_PORT or 8765")
    serve_cmd.add_argument("--db", default=None, help="default: SALES_AGENT_DB or ai_sales_agent.db")
    serve_cmd.add_argument("--no-demo", action="store_true",
                           help="do not seed fictional demo leads")
    imp = sub.add_parser("import", help="import leads/meetings JSON into SQLite")
    imp.add_argument("file")
    imp.add_argument("--db", default="ai_sales_agent.db")
    exp = sub.add_parser("export", help="export SQLite contents to JSON")
    exp.add_argument("file")
    exp.add_argument("--db", default="ai_sales_agent.db")
    return parser


_COMMANDS = {"demo": cmd_demo, "score": cmd_score, "classify": cmd_classify,
             "serve": cmd_serve, "import": cmd_import, "export": cmd_export}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (SalesAgentError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
