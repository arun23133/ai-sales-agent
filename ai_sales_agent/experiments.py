"""Outreach A/B experiment analytics with statistical guardrails.

Variant comparison uses a two-proportion z-test (normal approximation,
stdlib ``math`` only) and refuses to declare a winner on tiny samples —
the exact discipline that separates experimentation from superstition.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .errors import ValidationError

MIN_SAMPLE_PER_VARIANT = 30


@dataclass
class VariantStats:
    variant: str
    sent: int
    replies: int
    meetings: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.variant, str) or not self.variant.strip():
            raise ValidationError("variant must be a non-empty string")
        for name in ("sent", "replies", "meetings"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValidationError(f"{name} must be a non-negative integer")
        if self.replies > self.sent or self.meetings > self.sent:
            raise ValidationError("replies/meetings cannot exceed sent")

    @property
    def reply_rate(self) -> float:
        return self.replies / self.sent if self.sent else 0.0

    @property
    def meeting_rate(self) -> float:
        return self.meetings / self.sent if self.sent else 0.0

    def to_dict(self) -> dict:
        return {"variant": self.variant, "sent": self.sent,
                "replies": self.replies, "meetings": self.meetings,
                "reply_rate": round(self.reply_rate, 4),
                "meeting_rate": round(self.meeting_rate, 4)}


def _two_proportion_z(a: VariantStats, b: VariantStats) -> tuple[float, float]:
    """Return (z-score, two-tailed p-value) for reply-rate difference."""
    if a.sent == 0 or b.sent == 0:
        return 0.0, 1.0
    pooled = (a.replies + b.replies) / (a.sent + b.sent)
    if pooled in (0.0, 1.0):
        return 0.0, 1.0
    se = math.sqrt(pooled * (1 - pooled) * (1 / a.sent + 1 / b.sent))
    z = (a.reply_rate - b.reply_rate) / se if se else 0.0
    p_value = math.erfc(abs(z) / math.sqrt(2))
    return z, p_value


def compare_variants(a: VariantStats, b: VariantStats,
                     alpha: float = 0.05) -> dict:
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) \
            or not 0 < alpha < 1:
        raise ValidationError("alpha must be a number between 0 and 1")
    if a.variant == b.variant:
        raise ValidationError("variants must have different names")
    z, p_value = _two_proportion_z(a, b)
    enough_data = min(a.sent, b.sent) >= MIN_SAMPLE_PER_VARIANT
    significant = enough_data and p_value < alpha
    winner = None
    if significant:
        winner = a.variant if a.reply_rate > b.reply_rate else b.variant
    uplift = ((b.reply_rate - a.reply_rate) / a.reply_rate
              if a.reply_rate else None)
    return {
        "variants": [a.to_dict(), b.to_dict()],
        "z_score": round(z, 3), "p_value": round(p_value, 4),
        "alpha": alpha, "enough_data": enough_data,
        "significant": significant, "winner": winner,
        "relative_uplift_b_vs_a": round(uplift, 4) if uplift is not None else None,
        "verdict": (f"Variant {winner} wins on reply rate (p={p_value:.4f})"
                    if winner else
                    "No statistically significant winner yet — keep collecting data"
                    if enough_data else
                    f"Underpowered: need >={MIN_SAMPLE_PER_VARIANT} sends per variant"),
    }
