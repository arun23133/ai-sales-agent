"""Reply intent classification with an auditable keyword/rule engine.

Rules are ordered by business risk: an unsubscribe or a hard "no" must win
over a polite "thanks", so compliance intents are checked first. Every
result carries the matched phrases so a human can audit the decision.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .errors import ValidationError

# intent -> (phrases, recommended next action)
_RULES: list[tuple[str, tuple[str, ...], str]] = [
    ("unsubscribe", ("unsubscribe", "remove me", "stop emailing", "opt out"),
     "suppress_contact"),
    ("out_of_office", ("out of office", "on leave", "on vacation", "away from"),
     "reschedule_follow_up"),
    ("not_interested", ("not interested", "no thanks", "not a fit", "please stop"),
     "close_lost"),
    ("referral", ("talk to", "reach out to", "better person", "not the right person",
                  "loop in"),
     "create_referral_lead"),
    ("objection_price", ("too expensive", "no budget", "price", "cost", "pricing"),
     "send_roi_breakdown"),
    ("objection_timing", ("next quarter", "next year", "too busy", "later", "not now",
                          "bad timing"),
     "schedule_nurture"),
    ("interested", ("interested", "sounds good", "let's talk", "lets talk", "book",
                    "schedule", "demo", "send more", "tell me more"),
     "book_meeting"),
    ("question", ("how does", "what is", "can you", "do you", "?"),
     "answer_question"),
]

_POSITIVE = ("great", "thanks", "thank you", "perfect", "excellent", "love")
_NEGATIVE = ("annoying", "spam", "stop", "never", "hate", "waste")


@dataclass
class ReplyClassification:
    intent: str
    confidence: float
    sentiment: str  # positive | neutral | negative
    next_action: str
    matched_phrases: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "intent": self.intent, "confidence": self.confidence,
            "sentiment": self.sentiment, "next_action": self.next_action,
            "matched_phrases": self.matched_phrases,
        }


def _sentiment(text: str) -> str:
    pos = sum(text.count(w) for w in _POSITIVE)
    neg = sum(text.count(w) for w in _NEGATIVE)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def classify_reply(text: str) -> ReplyClassification:
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("reply text is required")
    lowered = re.sub(r"\s+", " ", text.strip().lower())
    for intent, phrases, action in _RULES:
        matched = [p for p in phrases if p in lowered]
        # A bare "?" is a weak signal; only count it if nothing else matched
        # in the question rule itself.
        if intent == "question" and matched == ["?"]:
            confidence = 0.55
        elif matched:
            confidence = min(0.6 + 0.15 * len(matched), 0.95)
        else:
            continue
        return ReplyClassification(intent, round(confidence, 2),
                                   _sentiment(lowered), action, matched)
    return ReplyClassification("unclear", 0.3, _sentiment(lowered),
                               "manual_review", [])
