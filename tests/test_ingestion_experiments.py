import unittest

from ai_sales_agent.errors import ValidationError
from ai_sales_agent.experiments import VariantStats, compare_variants
from ai_sales_agent.ingestion import ingest_csv, ingest_json, ingest_rows

CSV = """full_name,work_email,company_name,job_title,employees,vertical,page_views
Priya Sharma,priya@paynest.example,PayNest,VP of Sales,240,fintech,9
Priya Sharma,PRIYA@paynest.example,PayNest,,240,fintech,3
Bad Row,not-an-email,Nowhere,Intern,5,mining,0
"""


class TestIngestion(unittest.TestCase):
    def test_csv_aliases_dedupe_and_reject_report(self):
        report = ingest_csv(CSV)
        self.assertEqual(len(report.accepted), 1)
        self.assertEqual(report.merged, 1)
        self.assertEqual(len(report.rejected), 1)
        lead = report.accepted[0]
        self.assertEqual(lead.title, "VP of Sales")
        self.assertEqual(lead.page_views, 12)  # engagement merged, not dropped

    def test_json_ingestion(self):
        report = ingest_json('{"leads": [{"name": "A B", "email": "a@b.example",'
                             ' "company": "B"}]}')
        self.assertEqual(len(report.accepted), 1)

    def test_invalid_json_rejected(self):
        with self.assertRaises(ValidationError):
            ingest_json("{nope")

    def test_empty_csv_rejected(self):
        with self.assertRaises(ValidationError):
            ingest_csv("  ")

    def test_unknown_vendor_columns_ignored(self):
        report = ingest_rows([{"name": "A B", "email": "a@b.example",
                               "company": "B", "vendor_score": 99}])
        self.assertEqual(len(report.accepted), 1)


class TestExperiments(unittest.TestCase):
    def test_clear_winner_is_significant(self):
        result = compare_variants(VariantStats("A", 1000, 50),
                                  VariantStats("B", 1000, 90))
        self.assertTrue(result["significant"])
        self.assertEqual(result["winner"], "B")
        self.assertGreater(result["relative_uplift_b_vs_a"], 0.5)

    def test_tiny_sample_never_declares_winner(self):
        result = compare_variants(VariantStats("A", 10, 1),
                                  VariantStats("B", 10, 5))
        self.assertFalse(result["enough_data"])
        self.assertIsNone(result["winner"])

    def test_identical_variants_no_winner(self):
        result = compare_variants(VariantStats("A", 500, 50),
                                  VariantStats("B", 500, 50))
        self.assertFalse(result["significant"])

    def test_invalid_counts_rejected(self):
        with self.assertRaises(ValidationError):
            VariantStats("A", 10, 11)


if __name__ == "__main__":
    unittest.main()
