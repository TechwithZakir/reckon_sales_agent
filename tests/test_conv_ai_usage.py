"""Support assistant usage rules: auto-resolve eligibility, fixed texts, hand-over note, the meter (CA4). Pure: no Frappe."""
import unittest
from datetime import datetime, timedelta

from conv_assistant_fakes import SETTINGS

from reckon_sales_agent.conversations.assistant import usage as U
from reckon_sales_agent.conversations.assistant.graph import Context

NOW = datetime(2026, 12, 14, 12, 0)
LONG_AGO = NOW - timedelta(hours=30)


def conv(**kw):
    return {"status": "Open", "handoff_reason": None, "labels": [], "csat_rating": None, **kw}


def msg(kind, sender, status="Sent", at=LONG_AGO, **kw):
    return {"type": kind, "sender_type": sender, "delivery_status": status, "at": at, "ai_decision": None, **kw}


GOOD = [msg("Incoming", "Customer"), msg("Outgoing", "Assistant", "Sent")]


class AutoResolve(unittest.TestCase):
    def eligible(self, c=None, messages=None, hours=24):
        return U.eligible_for_auto_resolve(c or conv(), GOOD if messages is None else messages, NOW, hours)

    def test_a_quiet_answered_conversation_is_eligible(self):
        self.assertTrue(self.eligible())

    def test_not_before_the_quiet_time_has_passed(self):
        self.assertFalse(self.eligible(messages=[GOOD[0], msg("Outgoing", "Assistant", at=NOW - timedelta(hours=2))]))

    def test_each_blocker(self):
        cases = {
            "pending status": conv(status="Pending"), "resolved": conv(status="Resolved"),
            "handed over": conv(handoff_reason="no_knowledge"), "needs-human label": conv(labels=["needs-human"]),
            "low rating": conv(csat_rating=2), "bad rating": conv(csat_rating=1),
        }
        for name, c in cases.items():
            self.assertFalse(self.eligible(c), name)

    def test_a_person_wrote_a_reply(self):
        self.assertFalse(self.eligible(messages=[*GOOD, msg("Outgoing", "Agent"), msg("Outgoing", "Assistant")]))

    def test_unapproved_or_failed_answers(self):
        for status in ("Draft", "Pending approval", "Failed", "Cancelled"):
            self.assertFalse(self.eligible(messages=[GOOD[0], msg("Outgoing", "Assistant", status)]), status)

    def test_the_customer_wrote_last(self):
        self.assertFalse(self.eligible(messages=[*GOOD, msg("Incoming", "Customer")]))

    def test_no_assistant_answer_at_all(self):
        self.assertFalse(self.eligible(messages=[GOOD[0]]))
        self.assertFalse(self.eligible(messages=[]))

    def test_notes_and_activity_are_ignored(self):
        self.assertTrue(self.eligible(messages=[*GOOD, msg("Note", "Agent", at=LONG_AGO), msg("Activity", "System")]))

    def test_good_rating_is_fine(self):
        self.assertTrue(self.eligible(conv(csat_rating=5)))


class FixedTexts(unittest.TestCase):
    def test_company_text_wins_and_is_cut(self):
        self.assertEqual(U.handoff_message_for({"handoff_message": "  A person will reply soon.  "}, "en"), "A person will reply soon.")
        self.assertLessEqual(len(U.handoff_message_for({"handoff_message": "x" * 900}, "en")), 500)

    def test_default_text_per_language(self):
        self.assertNotEqual(U.handoff_message_for({}, "en"), U.handoff_message_for({}, "bn"))
        self.assertTrue(U.handoff_message_for({}, "xx"))

    def test_note_quotes_the_customer_and_lists_articles(self):
        note = U.handoff_note("The customer asked for a person.", "Please   help\nme", ["Refunds", "Refunds", "Delivery"])
        self.assertIn("“Please help me”", note)
        self.assertEqual(note.count("Refunds"), 1)
        self.assertIn("No article", U.handoff_note("x", "q", []))
        self.assertLessEqual(len(U.handoff_note("x", "q" * 5000, [])), 700)

    def test_static_texts_still_obey_every_send_condition(self):
        from reckon_sales_agent.conversations.assistant.policy import decide_send

        ctx = Context(settings={**SETTINGS, "auto_reply_enabled": 1}, inbox_mode="Auto reply")
        self.assertEqual(decide_send(U.static_facts("Acme", ctx)).outcome, "auto")
        for change, expected in (({"kill_switch": True}, "block"), ({"contact_blocked": True}, "block"),
                                 ({"inside_business_hours": False}, "draft"), ({"channel_allows_auto": False}, "draft"),
                                 ({"inbox_mode": "Draft for approval"}, "draft"), ({"inbox_mode": "Off"}, "block")):
            ctx = Context(settings={**SETTINGS, "auto_reply_enabled": 1}, inbox_mode="Auto reply")
            for key, value in change.items():
                setattr(ctx, key, value)
            self.assertEqual(decide_send(U.static_facts("Acme", ctx)).outcome, expected, change)


class Meter(unittest.TestCase):
    def test_meter_counts_characters_and_never_raises(self):
        meter = U.SupportMeter("Acme", None)
        meter.record("support-answer", "m", True, 100, 20, 5)
        meter.record("support-answer", "m", False, 50, 0, 5, "x")
        self.assertEqual((meter.chars_in, meter.chars_out), (150, 20))


if __name__ == "__main__":
    unittest.main()


class AnswerCost(unittest.TestCase):
    """Real answers get an estimated cost from the price table; test console runs are told apart from real answers."""

    def test_cost_uses_the_price_table(self):
        # sonnet 5.5: $2 in, $10 out per million tokens
        self.assertAlmostEqual(U.estimate_cost("claude-sonnet-5-5", 1_000_000, 100_000), 3.0, places=6)

    def test_unknown_model_or_no_tokens_costs_zero_not_an_error(self):
        self.assertEqual(U.estimate_cost("fake", 500, 500), 0.0)
        self.assertEqual(U.estimate_cost("", 0, 0), 0.0)
        self.assertEqual(U.estimate_cost("claude-sonnet-5-5", None, -4), 0.0)

    def test_a_small_real_answer_is_not_rounded_to_zero(self):
        self.assertGreater(U.estimate_cost("claude-haiku-5-5", 1200, 300), 0)

    def test_meter_remembers_the_model(self):
        meter = U.SupportMeter("Acme", None)
        meter.record("answer", "claude-sonnet-5-5", True, 400, 100, 5)
        meter.record("check", "", True, 40, 10, 5)
        self.assertEqual((meter.model, meter.chars_in, meter.chars_out), ("claude-sonnet-5-5", 440, 110))

    def test_labels(self):
        self.assertEqual(U.usage_label("support_answer", None), "Support test")
        self.assertEqual(U.usage_label("support_answer", "CONV-1"), "Support answer")
        self.assertEqual(U.usage_label("media", None), "")

    def test_spend_splits_answers_and_tests(self):
        rows = [{"feature": "support_answer", "reference_name": "C1", "quantity": 1, "cost_usd": 0.01, "input_tokens": 100, "output_tokens": 20},
                {"feature": "support_answer", "reference_name": None, "quantity": 1, "cost_usd": 0.02, "input_tokens": 200, "output_tokens": 30},
                {"feature": "", "reference_name": None, "quantity": 1, "cost_usd": None, "input_tokens": None, "output_tokens": None}]
        out = U.split_support_usage(rows)
        self.assertEqual(out["answers"]["calls"], 1)
        self.assertAlmostEqual(out["tests"]["cost"], 0.02 + 0.0, places=6)
        self.assertEqual(out["tests"]["calls"], 2)       # a row not yet filled in counts as a test (no conversation)

    def test_ledger_sink_routes_support_calls_to_the_support_row(self):
        from pathlib import Path

        src = (Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "usage.py").read_text(encoding="utf-8")
        self.assertIn('support = (record.feature or "") == "support_answer"', src)
        self.assertIn("elif usage_type == USAGE_SUPPORT_AI:", src)
