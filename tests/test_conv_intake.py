"""CA1: ``receive_message`` on an in-memory site: idempotency per Company, reopen window, and fault injection (a later
step that fails never loses the stored message). See conv_ca1_support for what the fake does and does not prove."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


class Base(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        from reckon_sales_agent.conversations import intake, service
        from reckon_sales_agent.conversations.types import InboundMessage
        self.intake, self.service, self.Inbound = intake, service, InboundMessage
        self.w.unique["Sales Chat Message"] = ["external_id"]
        self.calls = []

        def contact(company, inbound, channel):
            name = f"P-{company}-{inbound.sender_ref}"
            if not self.w.tables.get("Sales Prospect", {}).get(name):
                self.w.add("Sales Prospect", name, company=company, business_name=inbound.sender_name or "Visitor")
            return name

        intake._contact = contact
        intake._legacy_side_effects = lambda *a, **k: self.calls.append("legacy")

    def msg(self, ext="m1", text="Hello there", inbox="IN-A", thread="t1", sender="v1", at=NOW, **kw):
        base = dict(channel="Website", inbox=inbox, external_id=ext, thread_ref=thread, sender_ref=sender,
                    sender_name="Visitor", sender_email=None, sender_phone=None, text=text, html=None, at=at)
        base.update(kw)
        return self.Inbound(**base)

    def chat_messages(self, company="Acme Ltd"):
        return [m for m in self.w.rows("Sales Chat Message") if m["company"] == company]


class Happy(Base):
    def test_first_message_creates_everything(self):
        r = self.intake.receive_message("Acme Ltd", self.msg())
        self.assertTrue(r.created_conversation)
        self.assertFalse(r.duplicate)
        conv = self.w.row("Sales Conversation", r.conversation)
        self.assertEqual((conv["display_id"], conv["status"], conv["unread_for_agent"], conv["inbox"]), (1, "Open", 1, "IN-A"))
        self.assertEqual(conv["last_message_preview"], "Hello there")
        self.assertIsNotNone(conv["waiting_since"])
        stored = self.w.row("Sales Chat Message", r.message)
        self.assertEqual((stored["message_type"], stored["sender_type"], stored["conversation"]), ("Incoming", "Contact", r.conversation))
        self.assertTrue(stored["external_id"].startswith("c1:"))
        self.assertEqual(self.w.errors, [])
        self.assertEqual(self.calls, ["legacy"])

    def test_second_message_joins_the_open_conversation(self):
        a = self.intake.receive_message("Acme Ltd", self.msg("m1"))
        b = self.intake.receive_message("Acme Ltd", self.msg("m2", text="Another", at=NOW + timedelta(minutes=1)))
        self.assertEqual(a.conversation, b.conversation)
        self.assertFalse(b.created_conversation)
        self.assertEqual(self.w.row("Sales Conversation", a.conversation)["unread_for_agent"], 2)
        self.assertEqual(len(self.chat_messages()), 2)

    def test_other_thread_is_other_conversation_with_next_number(self):
        a = self.intake.receive_message("Acme Ltd", self.msg("m1", thread="t1"))
        b = self.intake.receive_message("Acme Ltd", self.msg("m2", thread="t2", sender="v2"))
        self.assertNotEqual(a.conversation, b.conversation)
        self.assertEqual(self.w.row("Sales Conversation", b.conversation)["display_id"], 2)

    def test_pending_and_snoozed_wake_up(self):
        a = self.intake.receive_message("Acme Ltd", self.msg("m1"))
        for status in ("Pending", "Snoozed"):
            self.w.row("Sales Conversation", a.conversation)["status"] = status
            self.intake.receive_message("Acme Ltd", self.msg(f"w-{status}"))
            self.assertEqual(self.w.row("Sales Conversation", a.conversation)["status"], "Open")

    def test_text_is_cleaned_and_never_logged(self):
        r = self.intake.receive_message("Acme Ltd", self.msg(text="Hi\x00 there\x07 secret-body"))
        self.assertNotIn("\x00", self.w.row("Sales Chat Message", r.message)["text"])
        self.assertEqual(self.w.errors, [])


class Idempotency(Base):
    def test_same_message_twice_is_one_message(self):
        a = self.intake.receive_message("Acme Ltd", self.msg("same"))
        b = self.intake.receive_message("Acme Ltd", self.msg("same"))
        self.assertTrue(b.duplicate)
        self.assertIsNone(b.message)
        self.assertEqual(b.conversation, a.conversation)
        self.assertEqual(len(self.chat_messages()), 1)
        self.assertEqual(self.w.row("Sales Conversation", a.conversation)["unread_for_agent"], 1)

    def test_two_companies_never_collide(self):
        a = self.intake.receive_message("Acme Ltd", self.msg("same"))
        b = self.intake.receive_message("Other Ltd", self.msg("same", inbox="IN-B"))
        self.assertFalse(b.duplicate)
        self.assertNotEqual(a.conversation, b.conversation)
        keys = [m["external_id"] for m in self.w.rows("Sales Chat Message")]
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual(self.intake.idem_key("A", "Website", "x"), self.intake.idem_key("A", "Website", "x"))
        self.assertNotEqual(self.intake.idem_key("A", "Website", "x"), self.intake.idem_key("B", "Website", "x"))
        self.assertNotEqual(self.intake.idem_key("A", "Website", "x"), self.intake.idem_key("A", "Email", "x"))

    def test_legacy_raw_id_in_same_company_is_a_duplicate(self):
        self.w.add("Sales Chat Message", company="Acme Ltd", channel="Web Chat", external_id="legacy-1", conversation="SC-9")
        r = self.intake.receive_message("Acme Ltd", self.msg("legacy-1"))
        self.assertTrue(r.duplicate)
        self.assertEqual(r.conversation, "SC-9")

    def test_raw_id_of_another_company_is_not_a_duplicate(self):
        self.w.add("Sales Chat Message", company="Other Ltd", channel="Web Chat", external_id="legacy-1", conversation="SC-9")
        r = self.intake.receive_message("Acme Ltd", self.msg("legacy-1"))
        self.assertFalse(r.duplicate)

    def test_a_concurrent_duplicate_hitting_the_unique_key_is_answered_as_duplicate(self):
        key = self.intake.idem_key("Acme Ltd", "Website", "race")
        original = self.w.frappe.db.get_value
        calls = {"n": 0}

        def blind_first(doctype, filters=None, *a, **k):  # the first dedupe lookup misses (the other worker commits late)
            if doctype == "Sales Chat Message" and isinstance(filters, dict) and "external_id" in filters and calls["n"] == 0:
                calls["n"] += 1
                return None
            return original(doctype, filters, *a, **k)

        self.w.add("Sales Chat Message", company="Acme Ltd", channel="Web Chat", external_id=key, conversation="SC-7")
        self.w.frappe.db.get_value = blind_first
        r = self.intake.receive_message("Acme Ltd", self.msg("race"))
        self.assertTrue(r.duplicate)
        self.assertEqual(len(self.chat_messages()), 1)


class Reopen(Base):
    def resolve(self, conv, when):
        row = self.w.row("Sales Conversation", conv)
        row.update(status="Resolved", resolved_on=when.replace(tzinfo=None))

    def test_inside_the_window_reopens_the_same_conversation(self):
        a = self.intake.receive_message("Acme Ltd", self.msg("m1"))
        self.resolve(a.conversation, NOW)
        b = self.intake.receive_message("Acme Ltd", self.msg("m2", at=NOW + timedelta(hours=10)))
        self.assertEqual(a.conversation, b.conversation)
        self.assertFalse(b.created_conversation)
        self.assertEqual(self.w.row("Sales Conversation", a.conversation)["status"], "Open")

    def test_outside_the_window_starts_a_new_conversation(self):
        self.w.row("Conv Inbox", "IN-A")["reopen_window_hours"] = 24
        a = self.intake.receive_message("Acme Ltd", self.msg("m1"))
        self.resolve(a.conversation, NOW)
        b = self.intake.receive_message("Acme Ltd", self.msg("m2", at=NOW + timedelta(hours=30)))
        self.assertNotEqual(a.conversation, b.conversation)
        self.assertTrue(b.created_conversation)
        self.assertEqual(self.w.row("Sales Conversation", b.conversation)["display_id"], 2)
        self.assertEqual(self.w.row("Sales Conversation", a.conversation)["status"], "Resolved")


class Validation(Base):
    def test_refusals(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
        bad = [(self.msg(text="   "), ValidationFailed), (self.msg(ext=""), ValidationFailed),
               (self.msg(thread=""), ValidationFailed), (self.msg(sender=""), ValidationFailed),
               (self.msg(ext="x" * 141), ValidationFailed), (self.msg(channel="Email"), ValidationFailed),
               (self.msg(channel="Carrier pigeon"), ValidationFailed), (self.msg(inbox="IN-B"), PermissionDenied),
               (self.msg(inbox="nope"), PermissionDenied)]
        for inbound, error in bad:
            with self.assertRaises(error, msg=inbound):
                self.intake.receive_message("Acme Ltd", inbound)
        self.assertEqual(self.chat_messages(), [])
        self.assertEqual(self.w.rows("Sales Conversation"), [])

    def test_a_turned_off_inbox_refuses(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        self.w.row("Conv Inbox", "IN-A")["enabled"] = 0
        with self.assertRaises(ValidationFailed):
            self.intake.receive_message("Acme Ltd", self.msg())

    def test_company_cannot_write_into_another_companys_inbox(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.intake.receive_message("Other Ltd", self.msg(inbox="IN-A"))


class FaultInjection(Base):
    STEPS = {"_start_sla": "sla", "_run_rules": "rules", "_assign": "assign", "_notify_owner": "notify",
             "_assistant": "assistant", "_legacy_side_effects": "legacy"}

    def test_a_failing_later_step_never_loses_the_message(self):
        secret = "my-card-4111-secret"
        for attr, step in self.STEPS.items():
            with self.subTest(step=step):
                w = S.World().standard_site().install()
                try:
                    from reckon_sales_agent.conversations import intake as I
                    from reckon_sales_agent.conversations.types import InboundMessage
                    w.unique["Sales Chat Message"] = ["external_id"]
                    I._contact = lambda c, i, ch, w=w: (w.add("Sales Prospect", "P1", company=c, business_name="V")
                                                         if "P1" not in w.tables.get("Sales Prospect", {}) else None) and "P1" or "P1"

                    def boom(*a, **k):
                        raise RuntimeError(secret)

                    setattr(I, attr, boom)
                    inbound = InboundMessage("Website", "IN-A", "m1", "t1", "v1", "V", None, None, secret, None, NOW)
                    r = I.receive_message("Acme Ltd", inbound)
                    self.assertFalse(r.duplicate)
                    self.assertEqual(len([m for m in w.rows("Sales Chat Message")]), 1)
                    self.assertEqual(w.row("Sales Chat Message", r.message)["conversation"], r.conversation)
                    self.assertTrue(w.errors, "the failure must be logged")
                    for title, message in w.errors:
                        self.assertNotIn(secret, f"{title} {message}")
                    # a retry of the same message is a duplicate, not a second copy
                    again = I.receive_message("Acme Ltd", inbound)
                    self.assertTrue(again.duplicate)
                    self.assertEqual(len(w.rows("Sales Chat Message")), 1)
                finally:
                    w.uninstall()

    def test_audit_and_realtime_failures_are_contained_too(self):
        self.service.audit = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("audit down"))
        self.service._publish = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("redis down"))
        r = self.intake.receive_message("Acme Ltd", self.msg())
        self.assertFalse(r.duplicate)
        self.assertEqual(len(self.chat_messages()), 1)
        self.assertGreaterEqual(len(self.w.errors), 2)

    def test_a_failure_inserting_the_message_itself_is_not_swallowed(self):
        self.w.fail_inserts.add("Sales Chat Message")
        with self.assertRaises(RuntimeError):
            self.intake.receive_message("Acme Ltd", self.msg())
        self.assertEqual(self.chat_messages(), [])


if __name__ == "__main__":
    unittest.main()
