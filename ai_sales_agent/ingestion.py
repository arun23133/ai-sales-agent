"""Bulk lead ingestion: CSV/JSON parsing, de-duplication and merge.

Real pipelines ingest messy lists from CRMs, enrichment vendors and CSV
exports. This module normalises field aliases, validates every row,
de-duplicates on email (merging engagement signals instead of dropping
them) and returns a full report — nothing is silently discarded.
"""
from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field

from .errors import ValidationError
from .models import Lead

_ALIASES = {
    "full_name": "name", "contact_name": "name",
    "work_email": "email", "email_address": "email",
    "company_name": "company", "organisation": "company", "organization": "company",
    "job_title": "title", "role": "title",
    "employees": "company_size", "headcount": "company_size",
    "vertical": "industry",
}
_INT_FIELDS = {"company_size", "page_views", "email_opens", "email_clicks",
               "replies", "meetings_booked"}


@dataclass
class IngestionReport:
    accepted: list[Lead] = field(default_factory=list)
    merged: int = 0
    rejected: list[dict] = field(default_factory=list)

    def summary(self) -> dict:
        return {"accepted": len(self.accepted), "merged_duplicates": self.merged,
                "rejected": self.rejected}


_SERVER_MANAGED = {"id", "created_at", "stage", "stage_history"}


def _normalise(row: dict) -> dict:
    # Two passes so an explicit canonical field beats a vendor alias for
    # the same field regardless of column order. Server-managed fields in
    # an import file are ignored, never trusted.
    cleaned: dict = {}
    for want_alias in (True, False):
        for key, value in row.items():
            if not isinstance(key, str) or value is None:
                continue
            lowered = key.strip().lower()
            canonical = _ALIASES.get(lowered, lowered)
            if (lowered in _ALIASES) != want_alias:
                continue
            if canonical not in Lead.__dataclass_fields__ or canonical in _SERVER_MANAGED:  # type: ignore[attr-defined]
                continue  # ignore vendor-specific extra columns
            if isinstance(value, str):
                value = value.strip()
                if not value and canonical not in ("name", "email", "company"):
                    continue
            if canonical in _INT_FIELDS and isinstance(value, str):
                number = float(value.replace(",", "") or 0)
                if number != int(number):
                    raise ValidationError(f"{canonical} must be a whole number")
                value = int(number)
            elif canonical == "funding_usd" and isinstance(value, str):
                value = float(value.replace(",", "").replace("$", "") or 0)
            elif canonical == "technologies" and isinstance(value, str):
                value = [t.strip() for t in value.replace(";", ",").split(",") if t.strip()]
            cleaned[canonical] = value
    return cleaned


def merge_leads(existing: Lead, incoming: Lead) -> Lead:
    """Keep the richest record: fill blanks, sum engagement, union tech."""
    for attr in ("title", "industry", "country", "website"):
        if not getattr(existing, attr) and getattr(incoming, attr):
            setattr(existing, attr, getattr(incoming, attr))
    existing.company_size = max(existing.company_size, incoming.company_size)
    existing.funding_usd = max(existing.funding_usd, incoming.funding_usd)
    for attr in ("page_views", "email_opens", "email_clicks", "replies",
                 "meetings_booked"):
        setattr(existing, attr, getattr(existing, attr) + getattr(incoming, attr))
    existing.technologies = sorted(set(existing.technologies) | set(incoming.technologies))
    return existing


def ingest_rows(rows: list[dict]) -> IngestionReport:
    if not isinstance(rows, list):
        raise ValidationError("rows must be a list of lead objects")
    if len(rows) > 10_000:
        raise ValidationError("bulk ingest is capped at 10000 rows per request")
    report = IngestionReport()
    by_email: dict[str, Lead] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            report.rejected.append({"row": index, "error": "row is not an object"})
            continue
        try:
            lead = Lead.from_dict(_normalise(row))
        except (ValidationError, ValueError, TypeError) as exc:
            report.rejected.append({"row": index, "error": str(exc)})
            continue
        if lead.email in by_email:
            merge_leads(by_email[lead.email], lead)
            report.merged += 1
        else:
            by_email[lead.email] = lead
            report.accepted.append(lead)
    return report


def ingest_csv(text: str) -> IngestionReport:
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("CSV content is empty")
    return ingest_rows(list(csv.DictReader(io.StringIO(text))))


def ingest_json(text: str) -> IngestionReport:
    if not isinstance(text, str):
        raise ValidationError("JSON ingestion expects text")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON: {exc}") from exc
    if isinstance(payload, dict):
        payload = payload.get("leads", [])
    if not isinstance(payload, list):
        raise ValidationError("JSON ingestion expects a list of lead objects")
    return ingest_rows(payload)
