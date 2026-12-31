"""Meeting slot generation, conflict detection and booking."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from .errors import ConflictError, ValidationError
from .models import Meeting


def generate_slots(day: date, duration_minutes: int = 30,
                   start_hour: int = 9, end_hour: int = 17,
                   existing: list[Meeting] | None = None) -> list[str]:
    """ISO-8601 slot starts on a business day, excluding booked conflicts."""
    if day.weekday() >= 5:
        return []
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int) \
            or not 5 <= duration_minutes <= 240:
        raise ValidationError("duration_minutes must be an integer between 5 and 240")
    if any(isinstance(h, bool) or not isinstance(h, int) for h in (start_hour, end_hour)) \
            or not 0 <= start_hour < end_hour <= 24:
        raise ValidationError("invalid business hours")
    def _aware(m: Meeting) -> datetime:
        start = m.start_dt
        return start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    booked = [(_aware(m), _aware(m) + timedelta(minutes=m.duration_minutes))
              for m in (existing or []) if m.status == "booked"]
    slots: list[str] = []
    cursor = datetime.combine(day, time(start_hour), tzinfo=timezone.utc)
    close = datetime.combine(day, time(end_hour), tzinfo=timezone.utc) \
        if end_hour < 24 else cursor + timedelta(hours=24 - start_hour)
    while cursor + timedelta(minutes=duration_minutes) <= close:
        end = cursor + timedelta(minutes=duration_minutes)
        if not any(cursor < b_end and end > b_start for b_start, b_end in booked):
            slots.append(cursor.isoformat())
        cursor += timedelta(minutes=duration_minutes)
    return slots


def book_meeting(meeting: Meeting, existing: list[Meeting],
                 start_hour: int = 9, end_hour: int = 17) -> Meeting:
    start = meeting.start_dt
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
        meeting.starts_at = start.isoformat()
    if start.weekday() >= 5:
        raise ValidationError("meetings cannot be booked on weekends")
    utc_start = start.astimezone(timezone.utc)
    if (utc_start.hour < start_hour
            or utc_start + timedelta(minutes=meeting.duration_minutes)
            > utc_start.replace(hour=0, minute=0, second=0, microsecond=0)
            + timedelta(hours=end_hour)):
        raise ValidationError(
            f"meetings must run within business hours {start_hour}:00-{end_hour}:00 UTC")
    end = start + timedelta(minutes=meeting.duration_minutes)
    for other in existing:
        if other.status != "booked":
            continue
        other_start = other.start_dt
        if other_start.tzinfo is None:
            other_start = other_start.replace(tzinfo=timezone.utc)
        other_end = other_start + timedelta(minutes=other.duration_minutes)
        if start < other_end and end > other_start:
            raise ConflictError(
                f"slot conflicts with existing meeting {other.id} at {other.starts_at}")
    return meeting


def cancel_meeting(meeting: Meeting) -> Meeting:
    if meeting.status not in ("booked", "cancelled"):
        raise ValidationError(f"unknown meeting status: {meeting.status!r}")
    if meeting.status == "cancelled":
        raise ConflictError(f"meeting {meeting.id} is already cancelled")
    meeting.status = "cancelled"
    return meeting
