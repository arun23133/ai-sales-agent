import json
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from pathlib import Path

from ai_sales_agent.analytics import dashboard
from ai_sales_agent.api import create_server
from ai_sales_agent.booking import book_meeting, cancel_meeting, generate_slots
from ai_sales_agent.config import Config
from ai_sales_agent.demo_data import demo_leads
from ai_sales_agent.errors import ConflictError, NotFoundError, ValidationError
from ai_sales_agent.models import Lead, Meeting
from ai_sales_agent.store import Store

MONDAY = date(2027, 1, 4)
SATURDAY = date(2027, 1, 2)


def make_lead(email="priya@paynest.example"):
    return Lead(name="Priya Sharma", email=email, company="PayNest",
                title="VP of Sales", industry="fintech", company_size=240)


class TestBooking(unittest.TestCase):
    def test_slots_on_business_day(self):
        slots = generate_slots(MONDAY, duration_minutes=60)
        self.assertEqual(len(slots), 8)  # 09:00-17:00 hourly
        self.assertTrue(slots[0].endswith("09:00:00+00:00"))

    def test_no_slots_on_weekend(self):
        self.assertEqual(generate_slots(SATURDAY), [])

    def test_booked_slot_is_excluded(self):
        existing = [Meeting(lead_id="x", starts_at="2027-01-04T09:00:00+00:00",
                            duration_minutes=60)]
        slots = generate_slots(MONDAY, duration_minutes=60, existing=existing)
        self.assertEqual(len(slots), 7)

    def test_conflicting_booking_rejected(self):
        existing = [Meeting(lead_id="x", starts_at="2027-01-04T10:00:00+00:00")]
        with self.assertRaises(ConflictError):
            book_meeting(Meeting(lead_id="y",
                                 starts_at="2027-01-04T10:15:00+00:00"), existing)

    def test_weekend_booking_rejected(self):
        with self.assertRaises(ValidationError):
            book_meeting(Meeting(lead_id="y",
                                 starts_at="2027-01-02T10:00:00+00:00"), [])

    def test_cancelled_meeting_frees_slot_and_double_cancel_fails(self):
        meeting = Meeting(lead_id="x", starts_at="2027-01-04T09:00:00+00:00",
                          duration_minutes=60)
        cancel_meeting(meeting)
        self.assertEqual(len(generate_slots(MONDAY, 60, existing=[meeting])), 8)
        with self.assertRaises(ConflictError):
            cancel_meeting(meeting)


class TestStore(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_add_get_list_delete_lead(self):
        lead = self.store.add_lead(make_lead())
        self.assertEqual(self.store.get_lead(lead.id).email, lead.email)
        self.assertEqual(len(self.store.list_leads()), 1)
        self.store.delete_lead(lead.id)
        with self.assertRaises(NotFoundError):
            self.store.get_lead(lead.id)

    def test_duplicate_email_conflicts(self):
        self.store.add_lead(make_lead())
        with self.assertRaises(ConflictError):
            self.store.add_lead(make_lead())

    def test_meeting_requires_existing_lead(self):
        with self.assertRaises(NotFoundError):
            self.store.add_meeting(Meeting(
                lead_id="missing", starts_at="2027-01-04T10:00:00+00:00"))

    def test_json_export_import_round_trip(self):
        lead = self.store.add_lead(make_lead())
        self.store.add_meeting(Meeting(
            lead_id=lead.id, starts_at="2027-01-04T10:00:00+00:00"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            self.store.export_json(path)
            other = Store(":memory:")
            counts = other.import_json(path)
            self.assertEqual(counts, {"leads": 1, "meetings": 1})
            self.assertEqual(other.list_leads()[0].email, lead.email)
            other.close()


class TestAnalytics(unittest.TestCase):
    def test_dashboard_shape_and_values(self):
        result = dashboard(demo_leads(),
                           replies=["Sounds good, book a demo", "Unsubscribe"])
        self.assertEqual(result["total_leads"], 4)
        self.assertEqual(sum(result["grade_distribution"].values()), 4)
        self.assertEqual(result["reply_intents"]["interested"], 1)
        self.assertEqual(result["reply_intents"]["unsubscribe"], 1)
        self.assertTrue(result["hot_leads"])

    def test_empty_dashboard(self):
        result = dashboard([])
        self.assertEqual(result["total_leads"], 0)
        self.assertEqual(result["average_score"], 0.0)


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store(":memory:")
        cls.server = create_server(Config(host="127.0.0.1", port=0),
                                   store=cls.store, seed_demo=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.store.close()

    def request(self, path, payload=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        if payload is None:
            with urllib.request.urlopen(url, timeout=5) as response:
                return response.status, json.loads(response.read())
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_health(self):
        status, body = self.request("/health")
        self.assertEqual((status, body["status"]), (200, "ok"))

    def test_seeded_leads_listed_with_scores(self):
        status, body = self.request("/api/leads")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body), 4)
        self.assertIn("score", body[0])

    def test_create_lead_then_advance_stage(self):
        status, body = self.request("/api/leads", {
            "name": "New Lead", "email": "new@acme.example", "company": "Acme",
            "title": "Head of Sales", "industry": "saas", "company_size": 120})
        self.assertEqual(status, 201)
        status, body = self.request(f"/api/leads/{body['id']}/stage",
                                    {"stage": "qualified"})
        self.assertEqual((status, body["stage"]), (200, "qualified"))

    def test_invalid_lead_returns_422(self):
        status, body = self.request("/api/leads", {"name": "X", "email": "bad",
                                                   "company": "Y"})
        self.assertEqual(status, 422)
        self.assertIn("error", body)

    def test_classify_and_analytics_endpoints(self):
        status, body = self.request("/api/replies/classify",
                                    {"text": "Interested, send more info"})
        self.assertEqual((status, body["intent"]), (200, "interested"))
        status, body = self.request("/api/analytics")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(body["total_leads"], 4)

    def test_unknown_route_404(self):
        try:
            self.request("/api/nope")
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 404)


if __name__ == "__main__":
    unittest.main()
