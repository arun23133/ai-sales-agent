import unittest

from ai_sales_agent.errors import ValidationError
from ai_sales_agent.models import ICP, Lead
from ai_sales_agent.scoring import grade_for, match_icp, rank_leads, score_lead


def make_lead(**overrides):
    data = {"name": "Priya Sharma", "email": "priya@paynest.example",
            "company": "PayNest", "title": "VP of Sales", "industry": "fintech",
            "company_size": 240, "country": "India"}
    data.update(overrides)
    return Lead(**data)


class TestLeadValidation(unittest.TestCase):
    def test_valid_lead_normalises_email(self):
        self.assertEqual(make_lead(email="  PRIYA@PayNest.example ").email,
                         "priya@paynest.example")

    def test_invalid_email_rejected(self):
        with self.assertRaises(ValidationError):
            make_lead(email="not-an-email")

    def test_missing_company_rejected(self):
        with self.assertRaises(ValidationError):
            make_lead(company="  ")

    def test_negative_engagement_rejected(self):
        with self.assertRaises(ValidationError):
            make_lead(page_views=-1)

    def test_unknown_field_rejected(self):
        with self.assertRaises(ValidationError):
            Lead.from_dict({"name": "A", "email": "a@b.example",
                            "company": "B", "surprise": 1})

    def test_first_name_and_domain(self):
        lead = make_lead()
        self.assertEqual(lead.first_name, "Priya")
        self.assertEqual(lead.domain, "paynest.example")


class TestScoring(unittest.TestCase):
    def test_strong_lead_scores_grade_a(self):
        lead = make_lead(page_views=9, email_opens=4, email_clicks=2, replies=1)
        result = score_lead(lead)
        self.assertGreaterEqual(result.total, 80)
        self.assertEqual(result.grade, "A")

    def test_weak_lead_scores_grade_d(self):
        lead = make_lead(title="Intern", industry="manufacturing",
                         company_size=9000, country="")
        self.assertEqual(score_lead(lead).grade, "D")

    def test_breakdown_sums_to_total(self):
        result = score_lead(make_lead(page_views=3, replies=2))
        self.assertEqual(sum(result.breakdown.values()), result.total)

    def test_engagement_is_capped(self):
        result = score_lead(make_lead(page_views=10_000, email_opens=10_000,
                                      email_clicks=10_000, replies=10_000,
                                      meetings_booked=10_000))
        self.assertLessEqual(result.engagement, 40)
        self.assertLessEqual(result.total, 100)

    def test_excluded_industry_gets_no_industry_points(self):
        result = score_lead(make_lead(industry="gambling"))
        self.assertEqual(result.breakdown["industry"], 0)

    def test_grade_boundaries(self):
        self.assertEqual([grade_for(s) for s in (80, 79, 60, 40, 39)],
                         ["A", "B", "B", "C", "D"])

    def test_rank_leads_hottest_first(self):
        hot = make_lead(email="hot@x.example", replies=2, page_views=10)
        cold = make_lead(email="cold@x.example", title="Intern",
                         industry="mining", company_size=5)
        ranked = rank_leads([cold, hot])
        self.assertEqual(ranked[0].lead_id, hot.id)


class TestICPMatch(unittest.TestCase):
    def test_perfect_match(self):
        self.assertEqual(match_icp(make_lead()).match_percent, 100)

    def test_partial_match_lists_misses(self):
        result = match_icp(make_lead(industry="mining", company_size=3))
        self.assertIn("industry", result.missed)
        self.assertIn("company_size", result.missed)
        self.assertLess(result.match_percent, 100)

    def test_disqualified_industry_zeroes_match(self):
        result = match_icp(make_lead(industry="gambling"))
        self.assertTrue(result.disqualified)
        self.assertEqual(result.match_percent, 0)

    def test_custom_icp_technology_criterion(self):
        icp = ICP(technologies=("salesforce",))
        self.assertIn("technologies",
                      match_icp(make_lead(technologies=["salesforce"]), icp).matched)
        self.assertIn("technologies", match_icp(make_lead(), icp).missed)

    def test_invalid_icp_range_rejected(self):
        with self.assertRaises(ValidationError):
            ICP(min_company_size=100, max_company_size=10)


if __name__ == "__main__":
    unittest.main()
