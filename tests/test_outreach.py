import unittest
from datetime import date

from ai_sales_agent.classifier import classify_reply
from ai_sales_agent.errors import InvalidTransitionError, ValidationError
from ai_sales_agent.models import Lead
from ai_sales_agent.pipeline import (allowed_transitions, funnel_conversion,
                                     stage_counts, transition)
from ai_sales_agent.scheduler import (add_business_days, due_follow_ups,
                                      schedule_sequence)
from ai_sales_agent.sequences import (available_tokens, generate_sequence,
                                      personalisation_tokens, render)


def make_lead(**overrides):
    data = {"name": "Priya Sharma", "email": "priya@paynest.example",
            "company": "PayNest", "title": "VP of Sales", "industry": "fintech"}
    data.update(overrides)
    return Lead(**data)


class TestSequences(unittest.TestCase):
    def test_sequence_has_email_and_linkedin_steps(self):
        steps = generate_sequence(make_lead())
        channels = [s.channel for s in steps]
        self.assertIn("email", channels)
        self.assertIn("linkedin", channels)
        self.assertEqual([s.day_offset for s in steps],
                         sorted(s.day_offset for s in steps))

    def test_personalisation_tokens_are_rendered(self):
        steps = generate_sequence(make_lead(), sender_name="Arun")
        self.assertIn("Priya", steps[0].body)
        self.assertIn("PayNest", steps[0].subject)
        self.assertNotIn("{", steps[0].body)

    def test_industry_pain_point_used(self):
        tokens = personalisation_tokens(make_lead(industry="ecommerce"))
        self.assertIn("cart abandonment", tokens["pain_point"])

    def test_variant_b_changes_subject(self):
        lead = make_lead()
        self.assertNotEqual(generate_sequence(lead, variant="A")[0].subject,
                            generate_sequence(lead, variant="B")[0].subject)

    def test_invalid_variant_rejected(self):
        with self.assertRaises(ValidationError):
            generate_sequence(make_lead(), variant="C")

    def test_channel_filter_and_max_steps(self):
        steps = generate_sequence(make_lead(), channels=("email",), max_steps=2)
        self.assertEqual(len(steps), 2)
        self.assertTrue(all(s.channel == "email" for s in steps))

    def test_unknown_token_is_an_error(self):
        with self.assertRaises(ValidationError):
            render("Hi {nickname}", {"first_name": "Priya"})

    def test_available_tokens_documented(self):
        self.assertIn("first_name", available_tokens())
        self.assertIn("pain_point", available_tokens())


class TestPipeline(unittest.TestCase):
    def test_happy_path_transitions(self):
        lead = make_lead()
        for stage in ("qualified", "contacted", "engaged", "meeting",
                      "opportunity", "won"):
            transition(lead, stage)
        self.assertEqual(lead.stage, "won")
        self.assertEqual(len(lead.stage_history), 6)

    def test_skipping_stages_rejected(self):
        with self.assertRaises(InvalidTransitionError):
            transition(make_lead(), "meeting")

    def test_lost_lead_can_reopen(self):
        lead = make_lead()
        transition(lead, "lost")
        transition(lead, "new")
        self.assertEqual(lead.stage, "new")

    def test_won_is_terminal(self):
        self.assertEqual(allowed_transitions("won"), [])

    def test_unknown_stage_rejected(self):
        with self.assertRaises(ValidationError):
            transition(make_lead(), "banana")

    def test_stage_counts_and_funnel(self):
        leads = [make_lead(email=f"l{i}@x.example") for i in range(3)]
        transition(leads[0], "qualified")
        self.assertEqual(stage_counts(leads)["qualified"], 1)
        self.assertAlmostEqual(funnel_conversion(leads)["qualified"], 1 / 3, places=3)


class TestScheduler(unittest.TestCase):
    def test_business_days_skip_weekend(self):
        friday = date(2027, 1, 1)  # Friday
        self.assertEqual(add_business_days(friday, 1), date(2027, 1, 4))  # Monday

    def test_zero_days_on_weekend_rolls_to_monday(self):
        saturday = date(2027, 1, 2)
        self.assertEqual(add_business_days(saturday, 0), date(2027, 1, 4))

    def test_negative_days_rejected(self):
        with self.assertRaises(ValidationError):
            add_business_days(date(2027, 1, 4), -1)

    def test_schedule_and_due_filtering(self):
        lead = make_lead()
        steps = generate_sequence(lead)
        schedule = schedule_sequence(lead, steps, start=date(2027, 1, 4))
        self.assertEqual(schedule[0].due_date, "2027-01-04")
        due = due_follow_ups(schedule, today=date(2027, 1, 4))
        self.assertEqual(len(due), 1)
        overdue = due_follow_ups(schedule, today=date(2027, 2, 1))
        self.assertEqual(len(overdue), len(schedule))


class TestClassifier(unittest.TestCase):
    def test_interested_reply(self):
        result = classify_reply("Sounds good, let's book a demo.")
        self.assertEqual(result.intent, "interested")
        self.assertEqual(result.next_action, "book_meeting")

    def test_unsubscribe_wins_over_politeness(self):
        result = classify_reply("Thanks, but please unsubscribe me.")
        self.assertEqual(result.intent, "unsubscribe")

    def test_price_objection(self):
        self.assertEqual(classify_reply("Too expensive, no budget.").intent,
                         "objection_price")

    def test_timing_objection(self):
        self.assertEqual(classify_reply("Bad timing, try next quarter.").intent,
                         "objection_timing")

    def test_out_of_office(self):
        self.assertEqual(classify_reply("I am out of office until Monday.").intent,
                         "out_of_office")

    def test_referral(self):
        self.assertEqual(
            classify_reply("Not the right person, talk to our VP.").intent, "referral")

    def test_unclear_reply_goes_to_manual_review(self):
        result = classify_reply("Ok.")
        self.assertEqual(result.intent, "unclear")
        self.assertEqual(result.next_action, "manual_review")

    def test_empty_reply_rejected(self):
        with self.assertRaises(ValidationError):
            classify_reply("   ")


if __name__ == "__main__":
    unittest.main()
