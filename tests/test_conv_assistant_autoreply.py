"""Auto reply path end to end with fake ports and a fake model: every Company setting that can stop an automatic send (CA4)."""
import unittest
from datetime import datetime, timedelta

from conv_assistant_fakes import FakePorts, not_answered

from reckon_sales_agent.conversations.assistant import graph
from reckon_sales_agent.conversations.assistant import usage as U

Q = "How long does delivery take in Dhaka?"


def run(question=Q, settings=None, **kw):
    kw.setdefault("inbox_mode", "Auto reply")
    ports = FakePorts(question=question, settings={"auto_reply_enabled": 1, **(settings or {})}, **kw)
    return graph.run_answer("Acme", "C1", "M1", "t", ports), ports


class CompanySettings(unittest.TestCase):
    def test_the_company_switch_off_keeps_every_answer_as_a_draft(self):
        a, ports = run(settings={"auto_reply_enabled": 0})
        self.assertEqual(a.decision.outcome, "draft")
        self.assertIn("auto_reply_not_enabled", a.decision.reasons)
        self.assertTrue(a.text)
        self.assertNotEqual(ports.recorded[-1]["decision"], "Sent")

    def test_more_sources_required_than_found_answers_nothing(self):
        a, ports = run(settings={"auto_reply_min_citations": 3})
        self.assertTrue(not_answered(a))
        self.assertIn("kept talking:verification", ports.recorded[-1]["decision_reason"])

    def test_a_lower_turn_cap_is_honoured(self):
        a, _ = run(settings={"max_ai_turns_per_conversation": 2}, ai_turns_used=2)
        self.assertEqual(a.handoff_reason, "turn_cap")
        a, _ = run(settings={"max_ai_turns_per_conversation": 2}, ai_turns_used=1)
        self.assertEqual(a.decision.outcome, "auto")

    def test_the_business_hours_flag_cannot_allow_a_night_time_send(self):
        for flag in (True, False):
            a, _ = run(inside_business_hours=False, require_business_hours=flag)
            self.assertEqual(a.decision.outcome, "draft", flag)
            self.assertIn("outside_business_hours", a.decision.reasons)

    def test_all_conditions_together_send_and_record_it(self):
        a, ports = run(settings={"auto_reply_min_citations": 1})
        self.assertEqual(a.decision.outcome, "auto")
        self.assertTrue(a.citations)
        self.assertEqual(ports.recorded[-1]["decision"], "Sent")

    def test_a_hand_over_never_carries_text_for_the_customer(self):
        a, _ = run("I want a refund and I will sue you")
        self.assertEqual(a.decision.outcome, "handoff")
        self.assertEqual(a.text, "")
        self.assertEqual(a.citations, ())

    def test_the_hand_over_message_is_the_company_text_in_any_language(self):
        settings = {"handoff_message": "A teammate will reply today."}
        for language in ("en", "bn"):
            self.assertEqual(U.handoff_message_for(settings, language), "A teammate will reply today.")


class AutoResolve(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 0)

    def messages(self, hours_ago, status="Sent", sender="Assistant"):
        at = self.NOW - timedelta(hours=hours_ago + 1)
        return [{"type": "Incoming", "sender_type": "Customer", "delivery_status": "Read", "at": at, "ai_decision": None},
                {"type": "Outgoing", "sender_type": sender, "delivery_status": status,
                 "at": self.NOW - timedelta(hours=hours_ago), "ai_decision": "Sent"}]

    CONV = {"status": "Open", "handoff_reason": None, "labels": [], "csat_rating": None}

    def test_resolves_only_after_the_company_chosen_quiet_time(self):
        for hours, expected in ((23, False), (24, True), (30, True)):
            got = U.eligible_for_auto_resolve(self.CONV, self.messages(hours), self.NOW, 24)
            self.assertEqual(got, expected, hours)

    def test_a_shorter_company_time_resolves_sooner(self):
        self.assertTrue(U.eligible_for_auto_resolve(self.CONV, self.messages(3), self.NOW, 2))
        self.assertFalse(U.eligible_for_auto_resolve(self.CONV, self.messages(3), self.NOW, 4))

    def test_a_person_reply_or_unsent_answer_blocks_it(self):
        self.assertFalse(U.eligible_for_auto_resolve(self.CONV, self.messages(48, sender="Agent"), self.NOW, 24))
        self.assertFalse(U.eligible_for_auto_resolve(self.CONV, self.messages(48, status="Draft"), self.NOW, 24))


if __name__ == "__main__":
    unittest.main()
