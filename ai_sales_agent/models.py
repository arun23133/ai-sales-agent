"""Domain models: leads, ICP definition, meetings and sequence steps."""
from __future__ import annotations

import math
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .errors import ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


STAGES = ("new", "qualified", "contacted", "engaged", "meeting",
          "opportunity", "won", "lost")


def _require(value: object, name: str) -> None:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(f"{name} is required")


def _string(value: object, name: str, *, required: bool = False) -> str:
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValidationError(f"{name} must be a {'non-empty ' if required else ''}string")
    return value


def _count(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"{name} must be a non-negative integer")
    return value


@dataclass
class Lead:
    name: str
    email: str
    company: str
    title: str = ""
    industry: str = ""
    company_size: int = 0
    country: str = ""
    website: str = ""
    technologies: list[str] = field(default_factory=list)
    funding_usd: float = 0.0
    page_views: int = 0
    email_opens: int = 0
    email_clicks: int = 0
    replies: int = 0
    meetings_booked: int = 0
    stage: str = "new"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: str = field(default_factory=lambda: utcnow().isoformat())
    stage_history: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        for name in ("name", "email", "company"):
            _string(getattr(self, name), name, required=True)
        for name in ("title", "industry", "country", "website", "id", "created_at"):
            _string(getattr(self, name), name, required=name in ("id", "created_at"))
        self.email = self.email.strip().lower()
        if not EMAIL_RE.match(self.email):
            raise ValidationError(f"invalid email address: {self.email!r}")
        _count(self.company_size, "company_size")
        for name in ("page_views", "email_opens", "email_clicks", "replies", "meetings_booked"):
            _count(getattr(self, name), name)
        if (isinstance(self.funding_usd, bool)
                or not isinstance(self.funding_usd, (int, float))
                or not math.isfinite(self.funding_usd) or self.funding_usd < 0):
            raise ValidationError("funding_usd must be a finite non-negative number")
        if not isinstance(self.technologies, (list, tuple)) or not all(
                isinstance(t, str) for t in self.technologies):
            raise ValidationError("technologies must be a list of strings")
        self.technologies = [t.strip().lower() for t in self.technologies if t.strip()]
        if self.stage not in STAGES:
            raise ValidationError(f"stage must be one of {STAGES}")
        if not isinstance(self.stage_history, list) or not all(
                isinstance(h, dict) for h in self.stage_history):
            raise ValidationError("stage_history must be a list of objects")
        try:
            datetime.fromisoformat(self.created_at)
        except ValueError as exc:
            raise ValidationError("created_at must be ISO-8601") from exc

    @property
    def first_name(self) -> str:
        return self.name.strip().split()[0]

    @property
    def domain(self) -> str:
        return self.email.rsplit("@", 1)[-1]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Lead":
        if not isinstance(data, dict):
            raise ValidationError("lead payload must be a JSON object")
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(data) - known
        if unknown:
            raise ValidationError(f"unknown lead fields: {sorted(unknown)}")
        missing = {"name", "email", "company"} - set(data)
        if missing:
            raise ValidationError(f"missing lead fields: {sorted(missing)}")
        return cls(**data)


@dataclass(frozen=True)
class ICP:
    """Ideal Customer Profile used for fit scoring and matching."""

    industries: tuple[str, ...] = ("fintech", "saas", "blockchain", "ecommerce")
    min_company_size: int = 11
    max_company_size: int = 5000
    title_keywords: tuple[str, ...] = (
        "vp", "head", "director", "chief", "founder", "manager", "lead",
    )
    countries: tuple[str, ...] = ()
    technologies: tuple[str, ...] = ()
    excluded_industries: tuple[str, ...] = ("gambling",)

    def __post_init__(self) -> None:
        _count(self.min_company_size, "min_company_size")
        _count(self.max_company_size, "max_company_size")
        if self.max_company_size < self.min_company_size:
            raise ValidationError("invalid ICP company-size range")
        for name in ("industries", "title_keywords", "countries",
                     "technologies", "excluded_industries"):
            value = getattr(self, name)
            if not isinstance(value, (list, tuple)) or not all(
                    isinstance(v, str) for v in value):
                raise ValidationError(f"{name} must be a list of strings")


@dataclass
class SequenceStep:
    day_offset: int
    channel: str  # "email" | "linkedin"
    subject: str
    body: str
    variant: str = "A"

    def __post_init__(self) -> None:
        _count(self.day_offset, "day_offset")
        if self.channel not in ("email", "linkedin"):
            raise ValidationError("channel must be 'email' or 'linkedin'")
        _string(self.subject, "subject")
        _string(self.body, "body", required=True)
        if self.variant not in ("A", "B"):
            raise ValidationError("variant must be 'A' or 'B'")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Meeting:
    lead_id: str
    starts_at: str  # ISO-8601
    duration_minutes: int = 30
    title: str = "Intro call"
    status: str = "booked"  # booked | cancelled
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def __post_init__(self) -> None:
        _string(self.lead_id, "lead_id", required=True)
        _string(self.title, "title", required=True)
        _string(self.id, "id", required=True)
        if self.status not in ("booked", "cancelled"):
            raise ValidationError("status must be 'booked' or 'cancelled'")
        if (isinstance(self.duration_minutes, bool)
                or not isinstance(self.duration_minutes, int)
                or not 5 <= self.duration_minutes <= 240):
            raise ValidationError("duration_minutes must be an integer between 5 and 240")
        _string(self.starts_at, "starts_at", required=True)
        try:
            datetime.fromisoformat(self.starts_at)
        except ValueError as exc:
            raise ValidationError(f"starts_at must be ISO-8601: {self.starts_at!r}") from exc

    @property
    def start_dt(self) -> datetime:
        return datetime.fromisoformat(self.starts_at)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Meeting":
        if not isinstance(data, dict):
            raise ValidationError("meeting payload must be a JSON object")
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(data) - known
        if unknown:
            raise ValidationError(f"unknown meeting fields: {sorted(unknown)}")
        missing = {"lead_id", "starts_at"} - set(data)
        if missing:
            raise ValidationError(f"missing meeting fields: {sorted(missing)}")
        return cls(**data)
