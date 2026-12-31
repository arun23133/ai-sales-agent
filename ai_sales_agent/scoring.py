"""Lead scoring (firmographic + engagement) and ICP matching.

Scoring is fully deterministic and explainable: every point is attributed
to a named signal in the returned breakdown, so a rep can see *why* a lead
scored the way it did instead of trusting a black box.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import ICP, Lead

SENIOR_TITLE_KEYWORDS = ("chief", "ceo", "cto", "cfo", "founder", "vp", "vice president")
MID_TITLE_KEYWORDS = ("head", "director", "manager", "lead")


@dataclass
class ScoreResult:
    lead_id: str
    total: int
    firmographic: int
    engagement: int
    grade: str
    breakdown: dict[str, int] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "lead_id": self.lead_id, "total": self.total,
            "firmographic": self.firmographic, "engagement": self.engagement,
            "grade": self.grade, "breakdown": self.breakdown, "reasons": self.reasons,
        }


def grade_for(total: int) -> str:
    if total >= 80:
        return "A"
    if total >= 60:
        return "B"
    if total >= 40:
        return "C"
    return "D"


def score_lead(lead: Lead, icp: ICP | None = None) -> ScoreResult:
    """Score a lead 0-100: up to 60 firmographic + up to 40 engagement."""
    icp = icp or ICP()
    breakdown: dict[str, int] = {}
    reasons: list[str] = []

    # --- Firmographic (max 60) ---
    industry = lead.industry.strip().lower()
    if industry in {i.lower() for i in icp.excluded_industries}:
        breakdown["industry"] = 0
        reasons.append(f"industry '{lead.industry}' is excluded by the ICP")
    elif industry in {i.lower() for i in icp.industries}:
        breakdown["industry"] = 20
        reasons.append(f"industry '{lead.industry}' matches the ICP")
    elif industry:
        breakdown["industry"] = 5
    else:
        breakdown["industry"] = 0

    if icp.min_company_size <= lead.company_size <= icp.max_company_size:
        breakdown["company_size"] = 15
        reasons.append(f"company size {lead.company_size} is inside the ICP band")
    elif lead.company_size > 0:
        breakdown["company_size"] = 4
    else:
        breakdown["company_size"] = 0

    title = lead.title.lower()
    if any(k in title for k in SENIOR_TITLE_KEYWORDS):
        breakdown["seniority"] = 15
        reasons.append(f"senior decision-maker title: {lead.title}")
    elif any(k in title for k in MID_TITLE_KEYWORDS):
        breakdown["seniority"] = 10
    elif title:
        breakdown["seniority"] = 3
    else:
        breakdown["seniority"] = 0

    if icp.countries and lead.country.lower() in {c.lower() for c in icp.countries}:
        breakdown["geography"] = 5
        reasons.append(f"country '{lead.country}' is a target market")
    elif not icp.countries and lead.country:
        breakdown["geography"] = 3
    else:
        breakdown["geography"] = 0

    tech_overlap = set(lead.technologies) & {t.lower() for t in icp.technologies}
    if tech_overlap:
        breakdown["technologies"] = 5
        reasons.append(f"uses target technologies: {sorted(tech_overlap)}")
    elif lead.funding_usd >= 1_000_000:
        breakdown["technologies"] = 5
        reasons.append("recent funding of $1M+ signals budget")
    else:
        breakdown["technologies"] = 0

    # --- Engagement (max 40, diminishing returns via caps) ---
    breakdown["page_views"] = min(lead.page_views, 10)
    breakdown["email_opens"] = min(lead.email_opens * 2, 8)
    breakdown["email_clicks"] = min(lead.email_clicks * 3, 9)
    breakdown["replies"] = min(lead.replies * 5, 10)
    breakdown["meetings"] = min(lead.meetings_booked * 3, 3)
    if lead.replies:
        reasons.append(f"replied {lead.replies} time(s) — strongest intent signal")

    firmographic = sum(breakdown[k] for k in
                       ("industry", "company_size", "seniority", "geography", "technologies"))
    engagement = sum(breakdown[k] for k in
                     ("page_views", "email_opens", "email_clicks", "replies", "meetings"))
    total = min(firmographic + engagement, 100)
    return ScoreResult(lead.id, total, firmographic, engagement,
                       grade_for(total), breakdown, reasons)


@dataclass
class ICPMatch:
    lead_id: str
    match_percent: int
    matched: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    disqualified: bool = False
    disqualifiers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "lead_id": self.lead_id, "match_percent": self.match_percent,
            "matched": self.matched, "missed": self.missed,
            "disqualified": self.disqualified, "disqualifiers": self.disqualifiers,
        }


def match_icp(lead: Lead, icp: ICP | None = None) -> ICPMatch:
    """Evaluate a lead against each ICP criterion independently."""
    icp = icp or ICP()
    matched: list[str] = []
    missed: list[str] = []
    disqualifiers: list[str] = []

    if lead.industry.lower() in {i.lower() for i in icp.excluded_industries}:
        disqualifiers.append(f"excluded industry: {lead.industry}")
    checks: list[tuple[str, bool]] = [
        ("industry", lead.industry.lower() in {i.lower() for i in icp.industries}),
        ("company_size", icp.min_company_size <= lead.company_size <= icp.max_company_size),
        ("title", any(k in lead.title.lower() for k in icp.title_keywords)),
    ]
    if icp.countries:
        checks.append(("country", lead.country.lower() in {c.lower() for c in icp.countries}))
    if icp.technologies:
        checks.append(("technologies",
                       bool(set(lead.technologies) & {t.lower() for t in icp.technologies})))
    for name, ok in checks:
        (matched if ok else missed).append(name)
    percent = round(100 * len(matched) / len(checks)) if checks else 0
    if disqualifiers:
        percent = 0
    return ICPMatch(lead.id, percent, matched, missed, bool(disqualifiers), disqualifiers)


def rank_leads(leads: list[Lead], icp: ICP | None = None) -> list[ScoreResult]:
    """Score and sort leads, hottest first (ties broken by engagement)."""
    results = [score_lead(lead, icp) for lead in leads]
    return sorted(results, key=lambda r: (r.total, r.engagement), reverse=True)
