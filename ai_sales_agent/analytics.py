"""Dashboard analytics computed from leads, replies and meetings."""
from __future__ import annotations

from collections import Counter

from .classifier import classify_reply
from .models import ICP, Lead, Meeting
from .pipeline import funnel_conversion, stage_counts
from .scoring import score_lead


def dashboard(leads: list[Lead], meetings: list[Meeting] | None = None,
              replies: list[str] | None = None, icp: ICP | None = None) -> dict:
    meetings = meetings or []
    replies = replies or []
    scores = [score_lead(lead, icp) for lead in leads]
    grades = Counter(s.grade for s in scores)
    industries = Counter(lead.industry or "unknown" for lead in leads)
    intents = Counter(classify_reply(r).intent for r in replies
                      if isinstance(r, str) and r.strip())
    booked = [m for m in meetings if m.status == "booked"]
    total = len(leads)
    return {
        "total_leads": total,
        "average_score": round(sum(s.total for s in scores) / total, 1) if total else 0.0,
        "grade_distribution": {g: grades.get(g, 0) for g in "ABCD"},
        "stage_counts": stage_counts(leads),
        "funnel_conversion": funnel_conversion(leads),
        "leads_by_industry": dict(sorted(industries.items(), key=lambda kv: -kv[1])),
        "reply_intents": dict(intents),
        # Rates are fractions of leads (0..1), not events per lead.
        "reply_rate": round(sum(1 for lead in leads if lead.replies) / total, 4) if total else 0.0,
        "meetings_booked": len(booked),
        "meeting_rate": round(len({m.lead_id for m in booked}) / total, 4) if total else 0.0,
        "hot_leads": [s.lead_id for s in sorted(scores, key=lambda s: -s.total)
                      if s.grade == "A"],
    }
