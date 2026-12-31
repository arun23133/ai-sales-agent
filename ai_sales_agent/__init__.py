"""AI Sales Agent — autonomous sales / BD agent platform (stdlib only)."""
from .analytics import dashboard
from .booking import book_meeting, cancel_meeting, generate_slots
from .classifier import classify_reply
from .errors import (ConflictError, InvalidTransitionError, NotFoundError,
                     SalesAgentError, ValidationError)
from .models import ICP, Lead, Meeting, SequenceStep
from .pipeline import allowed_transitions, funnel_conversion, stage_counts, transition
from .scheduler import add_business_days, due_follow_ups, schedule_sequence
from .scoring import grade_for, match_icp, rank_leads, score_lead
from .sequences import generate_sequence, personalisation_tokens
from .store import Store

__version__ = "1.0.0"
__all__ = [
    "ICP", "Lead", "Meeting", "SequenceStep", "Store",
    "SalesAgentError", "ValidationError", "NotFoundError", "ConflictError",
    "InvalidTransitionError", "score_lead", "match_icp", "rank_leads", "grade_for",
    "generate_sequence", "personalisation_tokens", "transition",
    "allowed_transitions", "stage_counts", "funnel_conversion",
    "add_business_days", "schedule_sequence", "due_follow_ups",
    "classify_reply", "generate_slots", "book_meeting", "cancel_meeting",
    "dashboard", "__version__",
]
from .experiments import VariantStats, compare_variants  # noqa: E402
from .ingestion import ingest_csv, ingest_json, ingest_rows  # noqa: E402

__all__ += ["VariantStats", "compare_variants", "ingest_csv", "ingest_json", "ingest_rows"]
