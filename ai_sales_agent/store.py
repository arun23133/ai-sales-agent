"""Persistence: SQLite store with JSON import/export.

Leads and meetings are stored as JSON documents in typed tables — this
keeps the schema stable while the domain model evolves, and the same
payload round-trips through the REST API and JSON files unchanged.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .errors import ConflictError, NotFoundError, ValidationError
from .models import Lead, Meeting

_SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,
    stage TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY, lead_id TEXT NOT NULL, payload TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # -- leads ---------------------------------------------------------
    def add_lead(self, lead: Lead) -> Lead:
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO leads (id, email, stage, payload) VALUES (?, ?, ?, ?)",
                    (lead.id, lead.email, lead.stage, json.dumps(lead.to_dict())))
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"a lead with email {lead.email} already exists") from exc
        return lead

    def find_lead_by_email(self, email: str) -> Lead | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload FROM leads WHERE email=?", (email,)).fetchone()
        return Lead.from_dict(json.loads(row["payload"])) if row else None

    def update_lead(self, lead: Lead) -> Lead:
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE leads SET email=?, stage=?, payload=? WHERE id=?",
                (lead.email, lead.stage, json.dumps(lead.to_dict()), lead.id))
            self._conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"lead {lead.id} not found")
        return lead

    def get_lead(self, lead_id: str) -> Lead:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload FROM leads WHERE id=?", (lead_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"lead {lead_id} not found")
        return Lead.from_dict(json.loads(row["payload"]))

    def list_leads(self, stage: str | None = None) -> list[Lead]:
        query = "SELECT payload FROM leads"
        params: tuple = ()
        if stage:
            query += " WHERE stage=?"
            params = (stage,)
        with self._lock:
            rows = self._conn.execute(query + " ORDER BY email", params).fetchall()
        return [Lead.from_dict(json.loads(r["payload"])) for r in rows]

    def delete_lead(self, lead_id: str) -> None:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM leads WHERE id=?", (lead_id,))
            self._conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"lead {lead_id} not found")

    # -- meetings ------------------------------------------------------
    def add_meeting(self, meeting: Meeting) -> Meeting:
        self.get_lead(meeting.lead_id)  # raises if the lead does not exist
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO meetings (id, lead_id, payload) VALUES (?, ?, ?)",
                    (meeting.id, meeting.lead_id, json.dumps(meeting.to_dict())))
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"a meeting with id {meeting.id} already exists") from exc
        return meeting

    def list_meetings(self) -> list[Meeting]:
        with self._lock:
            rows = self._conn.execute("SELECT payload FROM meetings").fetchall()
        return [Meeting.from_dict(json.loads(r["payload"])) for r in rows]

    # -- JSON import/export --------------------------------------------
    def export_json(self, path: str | Path) -> Path:
        payload = {
            "leads": [lead.to_dict() for lead in self.list_leads()],
            "meetings": [m.to_dict() for m in self.list_meetings()],
        }
        target = Path(path)
        try:
            target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError as exc:
            raise ValidationError(f"cannot export to {path}: {exc}") from exc
        return target

    def import_json(self, path: str | Path) -> dict[str, int]:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"cannot import {path}: {exc}") from exc
        if not isinstance(payload, dict):
            raise ValidationError("import file must contain a JSON object")
        raw_leads, raw_meetings = payload.get("leads", []), payload.get("meetings", [])
        if not isinstance(raw_leads, list) or not isinstance(raw_meetings, list):
            raise ValidationError("'leads' and 'meetings' must be lists")
        # Validate everything before writing anything, so a bad row cannot
        # leave a half-imported store behind.
        leads = [Lead.from_dict(item) for item in raw_leads]
        meetings = [Meeting.from_dict(item) for item in raw_meetings]
        emails = [lead.email for lead in leads]
        if len(set(emails)) != len(emails):
            raise ValidationError("import file contains duplicate lead emails")
        existing = {lead.email for lead in self.list_leads()}
        clash = existing & set(emails)
        if clash:
            raise ConflictError(f"leads already exist for: {sorted(clash)}")
        known_ids = {lead.id for lead in self.list_leads()} | {lead.id for lead in leads}
        for meeting in meetings:
            if meeting.lead_id not in known_ids:
                raise ValidationError(f"meeting references unknown lead {meeting.lead_id}")
        for lead in leads:
            self.add_lead(lead)
        for meeting in meetings:
            self.add_meeting(meeting)
        return {"leads": len(leads), "meetings": len(meetings)}
