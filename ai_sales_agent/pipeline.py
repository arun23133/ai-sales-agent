"""CRM pipeline stages with guarded transitions and conversion analytics."""
from __future__ import annotations

from collections import Counter

from .errors import InvalidTransitionError, ValidationError
from .models import STAGES, Lead, utcnow

# Forward progress is stepwise; "lost" is reachable from any open stage and
# a lost lead can be re-opened to "new". Won is terminal.
_ALLOWED: dict[str, set[str]] = {
    "new": {"qualified", "lost"},
    "qualified": {"contacted", "lost"},
    "contacted": {"engaged", "lost"},
    "engaged": {"meeting", "lost"},
    "meeting": {"opportunity", "lost"},
    "opportunity": {"won", "lost"},
    "won": set(),
    "lost": {"new"},
}


def allowed_transitions(stage: str) -> list[str]:
    if stage not in _ALLOWED:
        raise ValidationError(f"unknown pipeline stage: {stage!r}")
    return sorted(_ALLOWED[stage])


def transition(lead: Lead, new_stage: str, note: str = "") -> Lead:
    if not isinstance(note, str):
        raise ValidationError("note must be a string")
    if new_stage not in STAGES:
        raise ValidationError(f"unknown pipeline stage: {new_stage!r}")
    if new_stage == lead.stage:
        return lead
    if new_stage not in _ALLOWED.get(lead.stage, set()):
        raise InvalidTransitionError(
            f"cannot move lead from '{lead.stage}' to '{new_stage}'; "
            f"allowed: {allowed_transitions(lead.stage)}")
    lead.stage_history.append({
        "from": lead.stage, "to": new_stage,
        "at": utcnow().isoformat(), "note": note,
    })
    lead.stage = new_stage
    return lead


def stage_counts(leads: list[Lead]) -> dict[str, int]:
    counts = Counter(lead.stage for lead in leads)
    return {stage: counts.get(stage, 0) for stage in STAGES}


def funnel_conversion(leads: list[Lead]) -> dict[str, float]:
    """Share of leads that ever reached each stage (from stage history)."""
    if not leads:
        return {stage: 0.0 for stage in STAGES}
    reached: Counter[str] = Counter()
    for lead in leads:
        seen = {lead.stage} | {h.get("to") for h in lead.stage_history} | \
               {h.get("from") for h in lead.stage_history}
        seen &= set(STAGES)
        for stage in seen:
            reached[stage] += 1
    return {stage: round(reached.get(stage, 0) / len(leads), 4) for stage in STAGES}
