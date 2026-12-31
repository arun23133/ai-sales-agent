"""End-to-end example using the library API (fictional demo data).

Run from the project root:  python3 examples/demo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai_sales_agent import (Store, classify_reply, dashboard,  # noqa: E402
                            generate_sequence, rank_leads, transition)
from ai_sales_agent.demo_data import DEMO_REPLIES, demo_leads  # noqa: E402
from ai_sales_agent.scheduler import schedule_sequence  # noqa: E402


def main() -> None:
    store = Store(":memory:")
    leads = demo_leads()
    for lead in leads:
        store.add_lead(lead)

    print("Ranked leads (fictional demo data):")
    by_id = {lead.id: lead for lead in leads}
    for result in rank_leads(leads):
        lead = by_id[result.lead_id]
        print(f"  {result.total:>3}  grade {result.grade}  {lead.name} @ {lead.company}")

    top = by_id[rank_leads(leads)[0].lead_id]
    transition(top, "qualified")
    store.update_lead(top)
    print(f"\n{top.name} moved to '{top.stage}'. Outreach schedule:")
    steps = generate_sequence(top, sender_name="Arun")
    for follow_up in schedule_sequence(top, steps):
        print(f"  {follow_up.due_date}  {follow_up.channel:<8} {follow_up.subject}")

    print("\nReply classification:")
    for reply in DEMO_REPLIES:
        result = classify_reply(reply)
        print(f"  {result.intent:<18} -> {result.next_action}")

    print("\nDashboard totals:", dashboard(store.list_leads())["grade_distribution"])
    store.close()


if __name__ == "__main__":
    main()
