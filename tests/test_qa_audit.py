"""Regression tests from the QA audit (agency sign-off pass)."""
import json, os, threading, unittest, urllib.request, urllib.error
from datetime import date
from unittest import mock
from ai_sales_agent import Lead, Meeting, ValidationError, classify_reply, generate_sequence
from ai_sales_agent.api import DEMO_HTML, create_server
from ai_sales_agent.booking import book_meeting, generate_slots
from ai_sales_agent.config import Config
from ai_sales_agent.experiments import VariantStats, compare_variants
from ai_sales_agent.ingestion import ingest_csv, ingest_rows
from ai_sales_agent.sequences import render
from ai_sales_agent.store import Store

def lead(**kw):
    base = dict(name="A B", email="a@b.example", company="Co")
    base.update(kw); return Lead(**base)

class ModelValidationTests(unittest.TestCase):
    def test_non_string_name_rejected(self):
        with self.assertRaises(ValidationError): lead(name=123)
    def test_bool_and_float_counts_rejected(self):
        with self.assertRaises(ValidationError): lead(company_size=True)
        with self.assertRaises(ValidationError): lead(replies=1.5)
    def test_nan_funding_rejected(self):
        with self.assertRaises(ValidationError): lead(funding_usd=float("nan"))
    def test_bogus_stage_rejected(self):
        with self.assertRaises(ValidationError): lead(stage="bogus")
    def test_technologies_string_rejected(self):
        with self.assertRaises(ValidationError): lead(technologies="salesforce")
    def test_meeting_unknown_field_and_status(self):
        with self.assertRaises(ValidationError):
            Meeting.from_dict({"lead_id": "x", "starts_at": "2027-01-04T09:00:00+00:00", "zzz": 1})
        with self.assertRaises(ValidationError):
            Meeting(lead_id="x", starts_at="2027-01-04T09:00:00+00:00", status="maybe")

class IngestionTests(unittest.TestCase):
    def test_missing_csv_values_rejected_not_crash(self):
        report = ingest_csv("name,email,company,company_size\nA,a@b.example,Co,\n")
        self.assertEqual(len(report.accepted), 1)
    def test_server_managed_fields_ignored(self):
        report = ingest_rows([{"name": "A", "email": "a@b.example", "company": "Co",
                               "stage": "won", "id": "hacked"}])
        self.assertEqual(report.accepted[0].stage, "new")
        self.assertNotEqual(report.accepted[0].id, "hacked")
    def test_rows_must_be_list(self):
        with self.assertRaises(ValidationError): ingest_rows({"a": 1})
    def test_float_string_size(self):
        report = ingest_rows([{"name": "A", "email": "a@b.example",
                               "company": "Co", "company_size": "240.0"}])
        self.assertEqual(report.accepted[0].company_size, 240)

class SequenceBookingTests(unittest.TestCase):
    def test_render_format_spec_unknown_token(self):
        with self.assertRaises(ValidationError): render("{nope!r}", {})
        with self.assertRaises(ValidationError): render("{}", {})
    def test_max_steps_zero_rejected(self):
        with self.assertRaises(ValidationError): generate_sequence(lead(), max_steps=0)
    def test_naive_meeting_slots_no_crash(self):
        existing = [Meeting(lead_id="x", starts_at="2027-01-04T09:00:00")]
        slots = generate_slots(date(2027, 1, 4), existing=existing)
        self.assertNotIn("2027-01-04T09:00:00+00:00", slots)
    def test_booking_outside_business_hours_rejected(self):
        with self.assertRaises(ValidationError):
            book_meeting(Meeting(lead_id="x", starts_at="2027-01-04T03:00:00+00:00"), [])
    def test_classify_non_string(self):
        with self.assertRaises(ValidationError): classify_reply(123)
    def test_experiment_validation(self):
        with self.assertRaises(ValidationError): VariantStats("A", "10", 1)
        with self.assertRaises(ValidationError):
            compare_variants(VariantStats("A", 100, 10), VariantStats("A", 100, 5))

class ConfigStoreTests(unittest.TestCase):
    def test_invalid_log_level(self):
        with self.assertRaises(ValueError): Config(log_level="LOUD")
    def test_env_api_key_read(self):
        with mock.patch.dict(os.environ, {"SALES_AGENT_API_KEY": "s3cret"}):
            self.assertEqual(Config.from_env().api_key, "s3cret")
    def test_import_atomic_on_bad_row(self):
        store = Store()
        import tempfile, pathlib
        payload = {"leads": [lead().to_dict(),
                             {"name": "B", "email": "bad", "company": "Co"}]}
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "in.json"; path.write_text(json.dumps(payload))
            with self.assertRaises(ValidationError): store.import_json(path)
        self.assertEqual(store.list_leads(), [])

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.server = create_server(Config(port=0, api_key="key123"), store=Store())
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
    def tearDown(self): self.server.shutdown(); self.server.server_close()
    def req(self, path, method="GET", body=None, key="key123"):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
            method=method, headers={"Content-Type": "application/json", "X-API-Key": key})
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")
    def test_auth_required(self):
        self.assertEqual(self.req("/api/leads", key="wrong")[0], 401)
    def test_bad_types_return_422_not_drop(self):
        status, _ = self.req("/api/leads", "POST",
                             {"name": 123, "email": "a@b.example", "company": "Co"})
        self.assertEqual(status, 422)
        status, _ = self.req("/api/experiments/compare", "POST",
                             {"a": {"variant": "A", "sent": "x", "replies": 1}, "b": {}})
        self.assertEqual(status, 422)
    def test_server_managed_rejected(self):
        status, _ = self.req("/api/leads", "POST",
            {"name": "A", "email": "a@b.example", "company": "Co", "stage": "won"})
        self.assertEqual(status, 422)
    def test_ingest_merges_into_stored_lead(self):
        self.req("/api/leads", "POST",
                 {"name": "A", "email": "a@b.example", "company": "Co", "replies": 1})
        status, result = self.req("/api/leads/ingest", "POST", {"rows": [
            {"name": "A", "email": "a@b.example", "company": "Co", "replies": 2}]})
        self.assertEqual(status, 201)
        self.assertEqual(result["merged_duplicates"], 1)
        _, leads = self.req("/api/leads")
        self.assertEqual(leads[0]["replies"], 3)
    def test_dashboard_escapes_html(self):
        self.assertIn("esc(l.name)", DEMO_HTML)

if __name__ == "__main__":
    unittest.main()
