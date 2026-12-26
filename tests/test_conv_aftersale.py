"""After-sale support: whose records may be shown, and what happens to a reported problem."""
import sys
import types
import unittest
from unittest.mock import patch

from reckon_sales_agent.conversations.assistant import aftersale
from reckon_sales_agent.conversations.assistant import data_skills as ds
from reckon_sales_agent.conversations.assistant.identity_proof import proven_contact
from reckon_sales_agent.conversations.assistant.policy import reason_text
from reckon_sales_agent.conversations.types import AssistantAnswer, SendDecision

PHONE = "+8801712345678"
MAIL = "ann@example.com"


class Proof(unittest.TestCase):
    def test_whatsapp_proves_the_sending_number_only(self):
        self.assertEqual(proven_contact("WhatsApp", PHONE, "claimed@x.com", [("WhatsApp", PHONE)]), (None, PHONE))

    def test_email_proves_the_address_replies_go_to(self):
        self.assertEqual(proven_contact("Email", "<root@x>", "Ann@Example.com", [("Email", MAIL)]), (MAIL, None))

    def test_anything_doubtful_proves_nothing(self):
        nothing = (None, None)
        for channel, ref, email, senders in (
                ("Messenger", "psid", MAIL, [("Messenger", "psid")]),
                ("Instagram", "igid", MAIL, [("Instagram", "igid")]),
                ("Website", "s1", MAIL, [("Web Chat", "s1")]),
                ("Telegram", "55", MAIL, [("Web Chat", "55")]),
                ("WhatsApp", PHONE, MAIL, []),
                ("WhatsApp", PHONE, MAIL, [("WhatsApp", PHONE), ("WhatsApp", "+8801999999999")]),
                ("WhatsApp", PHONE, MAIL, [("WhatsApp", "+8801999999999")]),
                ("WhatsApp", PHONE, MAIL, [("Email", MAIL)]),
                ("Email", "r", MAIL, [("Email", "other@x.com")]),
                ("Email", "r", MAIL, [("Email", MAIL), ("Email", "other@x.com")]),
                ("Email", "r", None, [("Email", MAIL)]),
                ("Email", "r", MAIL, [("Email", None)])):
            self.assertEqual(proven_contact(channel, ref, email, senders), nothing, (channel, senders))


class Identity(unittest.TestCase):
    """The real backend against a stub ORM: the contact record's own email and phone are never used unless proven."""

    def identity(self, channel, sender, message_channel=None, confirmed=None):
        asked = []

        def get_value(doctype, filters, fields=None, as_dict=False):
            if doctype == "Sales Conversation":
                return {"prospect": "P1", "inbox": "I1", "visitor_session": None, "source_channel_ref": sender}
            if doctype == "Conv Inbox":
                return channel
            return {"email": "victim@x.com", "confirmed_at": confirmed, "crm_lead": None, "do_not_contact": 0}

        frappe = types.ModuleType("frappe")
        frappe.db = types.SimpleNamespace(get_value=get_value, exists=lambda *a: True)
        frappe.get_all = lambda *a, **k: [{"channel": message_channel or channel, "contact_id": sender}]
        backend = ds.FrappeDataBackend("Acme", "C1")
        with patch.dict(sys.modules, {"frappe": frappe}), \
                patch.object(backend, "_customer", lambda e, p: asked.append((e, p)) or (None, "")):
            backend.identity()
        return asked[0]

    def test_a_typed_or_merged_email_is_not_matched(self):
        self.assertEqual(self.identity("Messenger", "psid"), (None, None))
        self.assertEqual(self.identity("Website", "s1", "Web Chat", confirmed="2026-01-01"), (None, None))
        self.assertEqual(self.identity("Email", "attacker@x.com"), (None, None))

    def test_the_channel_address_is_matched(self):
        self.assertEqual(self.identity("WhatsApp", PHONE), (None, PHONE))
        self.assertEqual(self.identity("Email", "victim@x.com"), ("victim@x.com", None))


class Detect(unittest.TestCase):
    def test_problems(self):
        for text, kind in (("I want a refund", "refund"), ("You charged me twice", "billing"),
                           ("My parcel has not arrived", "delivery"), ("I haven't received my order", "delivery"),
                           ("The fan arrived broken", "faulty"), ("It doesn't work", "faulty"),
                           ("This is a complaint", "complaint"), ("I have a problem with my order", "problem"),
                           ("আমার পণ্যটি নষ্ট", "faulty"), ("আমি অর্ডার পাইনি", "delivery")):
            self.assertEqual(aftersale.detect_problem(text), kind, text)

    def test_ordinary_questions_are_not_problems(self):
        for text in ("Where is my order?", "What problem does your product solve?", "Show my unpaid invoices",
                     "Do you deliver to Sylhet?", "আমার অর্ডার কোথায়?", ""):
            self.assertIsNone(aftersale.detect_problem(text), text)


def answer(outcome, *reasons, text="model text"):
    return AssistantAnswer(answer_id="A1", text=text, citations=(), decision=SendDecision(outcome, reasons), language="en",
                           handoff_reason=reasons[0] if outcome == "handoff" else None)


class Review(unittest.TestCase):
    def review(self, given, question="The fan is broken", recorded=True):
        with patch.object(aftersale, "_record", return_value=recorded) as record:
            return aftersale.review("Acme", "C1", "M1", question, given), record

    def test_no_problem_leaves_the_answer_alone(self):
        given = answer("auto", "all_conditions_met")
        out, record = self.review(given, "Where is my order?")
        self.assertIs(out, given)
        record.assert_not_called()

    def test_a_problem_is_never_answered_by_the_model(self):
        for outcome in ("auto", "draft"):
            out, _ = self.review(answer(outcome, "x"))
            self.assertEqual((out.decision.outcome, out.handoff_reason, out.text), ("handoff", "customer_problem", ""))
        self.assertIn("task", reason_text("customer_problem"))

    def test_a_failed_task_is_not_claimed(self):
        out, _ = self.review(answer("auto", "x"), recorded=False)
        self.assertEqual((out.decision.outcome, out.handoff_reason), ("handoff", "needs_human"))

    def test_a_hand_over_keeps_its_reason_and_still_opens_a_task(self):
        given = answer("handoff", "refund", text="")
        out, record = self.review(given, "I want a refund")
        self.assertIs(out, given)
        record.assert_called_once()

    def test_a_switched_off_channel_records_but_stays_silent(self):
        given = answer("block", "whatsapp_auto_off", text="")
        out, record = self.review(given)
        self.assertIs(out, given)
        record.assert_called_once()

    def test_blocked_contact_or_person_in_charge_is_left_alone(self):
        for code in ("contact_blocked", "human_only"):
            _, record = self.review(answer("block", code, text=""))
            record.assert_not_called()

    def test_task_quotes_the_customer_as_unchecked(self):
        title, description, priority = aftersale.task_text("faulty", 12, "WhatsApp", "it is\nbroken " + "x" * 900)
        self.assertEqual((title, priority), ("Damaged, wrong or faulty item: request 12", "Medium"))
        self.assertIn("not checked", description)
        self.assertLess(len(description), 700)


if __name__ == "__main__":
    unittest.main()
