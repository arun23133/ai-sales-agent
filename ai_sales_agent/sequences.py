"""Multi-channel outreach sequence generation with personalisation tokens."""
from __future__ import annotations

import re
import string

from .errors import ValidationError
from .models import Lead, SequenceStep

PAIN_POINTS = {
    "fintech": "manual reconciliation slowing down your finance ops",
    "saas": "churn hiding in accounts nobody is watching",
    "blockchain": "compliance reviews blocking enterprise deals",
    "ecommerce": "cart abandonment eating your conversion rate",
    "healthcare": "patient onboarding paperwork piling up",
    "logistics": "shipment visibility gaps frustrating your customers",
}
DEFAULT_PAIN = "manual processes slowing your team down"

# (day_offset, channel, subject_a, subject_b, body_template)
_TEMPLATES: list[tuple[int, str, str, str, str]] = [
    (0, "email",
     "{company} + faster pipeline?",
     "Quick idea for {company}",
     "Hi {first_name},\n\nNoticed {company} is growing in {industry}. Teams like "
     "yours usually tell us {pain_point} is the bottleneck.\n\n"
     "Worth a 15-minute look at how similar teams fixed it?\n\nBest,\n{sender_name}"),
    (2, "linkedin", "", "",
     "Hi {first_name} — sent a short note by email about {pain_point} at "
     "{company}. Happy to share the 2-minute version here if easier."),
    (4, "email",
     "Re: {company}",
     "{first_name}, one number",
     "Hi {first_name},\n\nOne number: teams we work with cut the time spent on "
     "{pain_point} by roughly a third in the first quarter.\n\n"
     "Open to a brief intro this week?\n\n{sender_name}"),
    (7, "email",
     "Should I close the loop?",
     "Last try, {first_name}",
     "Hi {first_name},\n\nI will close the loop after this. If {pain_point} "
     "becomes a priority at {company}, reply with 'later' and I will check "
     "back next quarter.\n\nThanks for your time,\n{sender_name}"),
]

_TOKEN_RE = re.compile(r"\{([a-z_]+)\}")


def available_tokens() -> list[str]:
    tokens: set[str] = set()
    for _, _, subject_a, subject_b, body in _TEMPLATES:
        tokens.update(_TOKEN_RE.findall(subject_a + subject_b + body))
    return sorted(tokens)


def personalisation_tokens(lead: Lead, sender_name: str = "Alex") -> dict[str, str]:
    return {
        "first_name": lead.first_name,
        "name": lead.name,
        "company": lead.company,
        "title": lead.title or "your role",
        "industry": lead.industry or "your industry",
        "country": lead.country or "your market",
        "pain_point": PAIN_POINTS.get(lead.industry.strip().lower(), DEFAULT_PAIN),
        "sender_name": sender_name,
    }


def render(template: str, tokens: dict[str, str]) -> str:
    """Render ``{token}`` placeholders; unknown tokens are an error, never
    silently left in a customer-facing message."""
    if not isinstance(template, str) or not isinstance(tokens, dict):
        raise ValidationError("template must be a string and tokens an object")
    fields = [name for _, name, _, _ in string.Formatter().parse(template)]
    unknown = [name for name in fields if name is not None and name not in tokens]
    if unknown:
        raise ValidationError(f"unknown personalisation tokens: {sorted(set(unknown))}")
    try:
        return string.Formatter().vformat(template, (), tokens)
    except (ValueError, KeyError, IndexError) as exc:
        raise ValidationError(f"invalid personalisation template: {exc}") from exc


def generate_sequence(
    lead: Lead,
    sender_name: str = "Alex",
    variant: str = "A",
    channels: tuple[str, ...] = ("email", "linkedin"),
    max_steps: int | None = None,
) -> list[SequenceStep]:
    if variant not in ("A", "B"):
        raise ValidationError("variant must be 'A' or 'B'")
    if not isinstance(sender_name, str) or not sender_name.strip():
        raise ValidationError("sender_name must be a non-empty string")
    if max_steps is not None and (isinstance(max_steps, bool)
                                  or not isinstance(max_steps, int) or max_steps < 1):
        raise ValidationError("max_steps must be a positive integer")
    if isinstance(channels, str) or not isinstance(channels, (list, tuple)):
        raise ValidationError("channels must be a list of channel names")
    invalid = set(channels) - {"email", "linkedin"}
    if invalid:
        raise ValidationError(f"unsupported channels: {sorted(invalid)}")
    tokens = personalisation_tokens(lead, sender_name)
    steps: list[SequenceStep] = []
    for day, channel, subject_a, subject_b, body in _TEMPLATES:
        if channel not in channels:
            continue
        subject = subject_a if variant == "A" else subject_b
        steps.append(SequenceStep(
            day_offset=day, channel=channel,
            subject=render(subject, tokens) if subject else "",
            body=render(body, tokens), variant=variant,
        ))
        if max_steps is not None and len(steps) >= max_steps:
            break
    if not steps:
        raise ValidationError("sequence has no steps for the requested channels")
    return steps
