"""Support assistant policy: when it may answer, draft, hand over or stay silent (CA4). Facts only, never a confidence score."""
import dataclasses
import unittest

from reckon_sales_agent.conversations.assistant import language as L
from reckon_sales_agent.conversations.assistant import policy as PO
from reckon_sales_agent.conversations.types import SendFacts

OK = SendFacts(company="Acme", inbox_mode="Auto reply", conversation_ai_mode="Company default", auto_reply_enabled=True,
               inside_business_hours=True, require_business_hours=True, kill_switch=False, contact_blocked=False,
               suppressed=False, consent_withdrawn=False, channel_allows_auto=True, topic_blocked=False, sensitive=False,
               verified=True, citations=2, min_citations=1, ai_turns_used=1, ai_turns_max=8, quota_ok=True)


def facts(**kw):
    return dataclasses.replace(OK, **kw)


class DecideSend(unittest.TestCase):
    def test_every_condition_met_sends_automatically(self):
        d = PO.decide_send(OK)
        self.assertEqual((d.outcome, d.reasons), ("auto", ("all_conditions_met",)))

    def test_each_single_failing_condition_stops_the_automatic_send(self):
        """One failing condition each: the answer must never go out on its own. Parameterised over every fact."""
        cases = {
            "auto_reply_enabled": (False, "draft"), "inside_business_hours": (False, "draft"),
            "channel_allows_auto": (False, "draft"), "sensitive": (True, "draft"),
            "inbox_mode": ("Draft for approval", "draft"), "verified": (False, "handoff"), "topic_blocked": (True, "handoff"),
            "quota_ok": (False, "handoff"), "kill_switch": (True, "block"), "contact_blocked": (True, "block"),
            "suppressed": (True, "block"), "consent_withdrawn": (True, "block"),
        }
        for name, (value, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(PO.decide_send(facts(**{name: value})).outcome, expected, name)

    def test_silent_modes(self):
        for mode in ("Off", "Copilot only"):
            self.assertEqual(PO.decide_send(facts(inbox_mode=mode)).outcome, "block", mode)
        self.assertEqual(PO.decide_send(facts(conversation_ai_mode="Human only")).outcome, "block")

    def test_too_few_citations_hands_over(self):
        self.assertEqual(PO.decide_send(facts(citations=0)).outcome, "handoff")
        self.assertEqual(PO.decide_send(facts(citations=1, min_citations=2)).outcome, "handoff")

    def test_turn_cap_hands_over(self):
        self.assertEqual(PO.decide_send(facts(ai_turns_used=8)).outcome, "handoff")

    def test_business_hours_cannot_be_relaxed(self):
        d = PO.decide_send(facts(inside_business_hours=False, require_business_hours=False))
        self.assertNotEqual(d.outcome, "auto")

    def test_draft_mode_never_sends_even_when_everything_is_fine(self):
        self.assertEqual(PO.decide_send(facts(inbox_mode="Draft for approval")).outcome, "draft")

    def test_a_blocked_contact_beats_everything_else(self):
        self.assertEqual(PO.decide_send(facts(contact_blocked=True, quota_ok=False, verified=False)).outcome, "block")

    def test_decision_is_deterministic(self):
        self.assertEqual(PO.decide_send(OK), PO.decide_send(OK))


class Intents(unittest.TestCase):
    def test_sensitive_requests_go_to_a_person(self):
        for text, intent in [("I want a refund", "refund"), ("আমি রিফান্ড চাই", "refund"), ("speak to a human please", "person"),
                             ("this is a scam, I will sue you", "legal"), ("give me your password", "personal_data"),
                             ("my medicine caused an allergy", "health"), ("এটা বাজে সার্ভিস", "angry"),
                             ("মামলা করব", "legal"), ("I need to go to hospital now", "health")]:
            self.assertIn(intent, PO.classify_intents(text), text)
            self.assertTrue(PO.handoff_intent(PO.classify_intents(text)) or intent == "pricing", text)

    def test_pricing_is_flagged_but_not_an_immediate_handover(self):
        intents = PO.classify_intents("what is the price?")
        self.assertIn("pricing", intents)
        self.assertIsNone(PO.handoff_intent(intents))

    def test_ordinary_questions_are_not_sensitive(self):
        for text in ("How do I reset my login?", "What time do you open?", "ডেলিভারি কতদিন লাগে?"):
            self.assertFalse(PO.classify_intents(text) & PO.HANDOFF_NOW, text)

    def test_company_blocked_topics(self):
        self.assertEqual(PO.classify_intents("tell me about politics", ["politics"]), {"blocked_topic"})
        self.assertTrue(PO.topic_blocked("Our Warranty terms?", "warranty\ninsurance"))
        self.assertFalse(PO.topic_blocked("opening hours", "warranty"))
        self.assertEqual(PO.parse_blocked_topics("a\n\n b ,c"), ["a", "b", "c"])

    def test_every_reason_has_plain_text(self):
        for code in PO.REASONS:
            self.assertTrue(PO.reason_text(code).endswith("."), code)
        self.assertTrue(PO.reason_text("something_new"))


class Language(unittest.TestCase):
    def test_detection(self):
        self.assertEqual(L.detect_language("Where is my order?"), "en")
        self.assertEqual(L.detect_language("আমার অর্ডার কোথায়?"), "bn")
        self.assertEqual(L.detect_language("amar order kothay"), "banglish")
        self.assertEqual(L.detect_language(""), "en")

    def test_reply_language(self):
        self.assertEqual(L.reply_language("bn"), "bn")
        self.assertEqual(L.reply_language("banglish", ("en", "bn"), "Bangla"), "bn")
        self.assertEqual(L.reply_language("banglish", ("en", "bn"), "English"), "en")
        self.assertEqual(L.reply_language("bn", ("en",), "Bangla"), "en")

    def test_matches_language(self):
        self.assertTrue(L.matches_language("Your order is on the way.", "en"))
        self.assertTrue(L.matches_language("আপনার অর্ডার পথে আছে।", "bn"))
        self.assertFalse(L.matches_language("আপনার অর্ডার পথে আছে।", "en"))
        self.assertFalse(L.matches_language("Your order is on the way.", "bn"))

    def test_parse_languages(self):
        self.assertEqual(L.parse_languages("en, bn"), ("en", "bn"))
        self.assertEqual(L.parse_languages("xx"), ("en",))


class OfferWordTests(unittest.TestCase):
    def test_asking_what_is_offered_is_not_a_price_question(self):
        for text in ("What products do you offer?", "What do you offer?", "Which services does Reckon offer?"):
            self.assertNotIn("pricing", PO.classify_intents(text), text)

    def test_asking_for_a_deal_still_is(self):
        for text in ("Any offer?", "Do you have any offers now?", "Is there a special offer?", "What is the offer price?"):
            self.assertIn("pricing", PO.classify_intents(text), text)


if __name__ == "__main__":
    unittest.main()
