"""Follow-up scheduling on business days (weekends are skipped)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .errors import ValidationError
from .models import Lead, SequenceStep


def add_business_days(start: date, days: int) -> date:
    """Add ``days`` business days; ``days=0`` returns the next business day
    if ``start`` falls on a weekend, otherwise ``start`` itself."""
    if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 3660:
        raise ValidationError("days must be an integer between 0 and 3660")
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    while current.weekday() >= 5:
        current += timedelta(days=1)
    return current


@dataclass
class FollowUp:
    lead_id: str
    due_date: str
    channel: str
    subject: str
    step_index: int
    status: str = "scheduled"  # scheduled | due | overdue

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def schedule_sequence(lead: Lead, steps: list[SequenceStep],
                      start: date | None = None) -> list[FollowUp]:
    start = start or date.today()
    return [
        FollowUp(
            lead_id=lead.id,
            due_date=add_business_days(start, step.day_offset).isoformat(),
            channel=step.channel, subject=step.subject, step_index=index,
        )
        for index, step in enumerate(steps)
    ]


def classify_due(follow_ups: list[FollowUp], today: date | None = None) -> list[FollowUp]:
    today = today or date.today()
    for item in follow_ups:
        try:
            due = date.fromisoformat(item.due_date)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"invalid due_date: {item.due_date!r}") from exc
        item.status = "overdue" if due < today else "due" if due == today else "scheduled"
    return follow_ups


def due_follow_ups(follow_ups: list[FollowUp], today: date | None = None) -> list[FollowUp]:
    """Everything a rep should act on today (due + overdue), oldest first."""
    classify_due(follow_ups, today)
    actionable = [f for f in follow_ups if f.status in ("due", "overdue")]
    return sorted(actionable, key=lambda f: f.due_date)
