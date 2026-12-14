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
