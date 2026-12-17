"""WA2: WhatsApp receipts onto the Conversation message, and approved templates in the inbox (fakes only)."""
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from test_conv_messages import Base as MsgBase  # noqa: E402
from test_conv_service import CO  # noqa: E402


class Pure(unittest.TestCase):
    def test_states_only_move_forward(self):
        from reckon_sales_agent.conversations.wa_status import next_state as n
        self.assertEqual(n("Sent", "Delivered"), "Delivered")
        self.assertEqual(n("Delivered", "Read"), "Read")
        self.assertIsNone(n("Read", "Delivered"))
        self.assertIsNone(n("Delivered", "Sent"))
        self.assertIsNone(n("Sent", "Sent"))
        self.assertEqual(n("Queued", "Sent"), "Sent")

    def test_failure_never_follows_delivery_and_never_comes_back(self):
        from reckon_sales_agent.conversations.wa_status import next_state as n
        self.assertEqual(n("Sent", "Failed"), "Failed")
        self.assertIsNone(n("Delivered", "Failed"))
        self.assertIsNone(n("Read", "Failed"))
        self.assertIsNone(n("Failed", "Delivered"))
        self.assertIsNone(n("Cancelled", "Sent"))

    def test_plain_reasons(self):
        from reckon_sales_agent.conversations import wa_status as W
        self.assertEqual(W.failure_reason("131047"), W.WINDOW)
        self.assertEqual(W.failure_reason("131026"), W.NOT_ON_WHATSAPP)
        self.assertEqual(W.failure_reason("130429"), W.PAUSED)
        self.assertEqual(W.failure_reason(None, "Re-engagement message"), W.WINDOW)
        self.assertEqual(W.failure_reason("999999", "boom"), W.UNKNOWN)
        for text in W.REASONS:
            self.assertLessEqual(len(text), 140)
            for bad in ("token", "Bearer", "{", "http"):
                self.assertNotIn(bad, text)

    def test_every_reason_has_a_bangla_string(self):
        import csv

        from reckon_sales_agent.conversations import wa_status as W
        root = Path(__file__).parents[1] / "reckon_sales_agent" / "translations"
        have = set()
        for name in ("bn.csv", "conv_ca1_bn.csv"):
            if (root / name).exists():
                with open(root / name, encoding="utf-8", newline="") as fh:
                    rows = list(csv.reader(fh))
                self.assertEqual([r for r in rows if len(r) != 2], [], f"{name}: every row needs exactly two columns")
                have |= {r[0] for r in rows if r[1].strip()}
        from reckon_sales_agent.conversations import wa_connection
        self.assertEqual([t for t in (*W.REASONS, wa_connection.RECONNECT, "Connect your WhatsApp number first.",
                                                       "Your WhatsApp is not connected. Connect it again first.") if t not in have], [])

    def test_template_values(self):
        from reckon_sales_agent.providers.whatsapp_templates import (
            WhatsAppTemplate,
            clean_param,
            count_params,
        )
        self.assertEqual(count_params("Hi {{1}}, order {{2}} is ready"), 2)
        self.assertEqual(count_params("No holes"), 0)
        t = WhatsAppTemplate("t", "en", "Utility", "Hi {{1}}, order {{2}}", 2)
        self.assertEqual(t.preview(("Ana", "55")), "Hi Ana, order 55")
        self.assertEqual(t.preview(("Ana",)), "Hi Ana, order {{2}}")
        self.assertEqual(clean_param("a, b\n c"), "a b c")


class FakeTemplates:
    def __init__(self, items):
        self.items, self.asked = items, []

    def approved(self, account):
        self.asked.append(account)
        return list(self.items.get(account, []))


class Base(MsgBase):
    def setUp(self):
        super().setUp()
        from reckon_sales_agent.conversations.channels.whatsapp import WhatsAppAdapter
        from reckon_sales_agent.conversations.intake import idem_key
        from reckon_sales_agent.providers.whatsapp_templates import WhatsAppTemplate
        self.idem = idem_key
        self.sent = []

        def sender(company, recipient, text, template, params=(), language="en"):
            self.sent.append((company, recipient, text, template, tuple(params)))
            return "wamid.1"

        messages = self.messages
        self.wa = WhatsAppAdapter(sender=sender, context=lambda m: {"thread_ref": "8801700000000"})
        messages._adapter = lambda channel_type: self.wa
        self.w.row("Conv Inbox", "IN-O")["whatsapp_account"] = "WA-1"
        self.w.row("Sales Agent Settings", CO)["whatsapp_account"] = "WA-1"
        self.w.row("Sales Agent Settings", "Other Ltd")["whatsapp_account"] = "WA-2"
        self.wc = self.conv(inbox="IN-O", assigned="ag@x.com", last_inbound_at=self.service.utcnow(), waiting_since=self.service.utcnow())
        self.templates = FakeTemplates({
            "WA-1": [WhatsAppTemplate("order_ready", "en", "Utility", "Hi {{1}}, order {{2}} is ready", 2),
                     WhatsAppTemplate("hello", "en", "Utility", "Hello again", 0)],
            "WA-2": [WhatsAppTemplate("theirs", "en", "Utility", "Other company", 0)]})

    def sent_message(self, status="Sent", external="wamid.1", created=True):
        name = self.messages._store_outgoing(CO, self.messages._conv(CO, self.wc), self.messages._inbox(CO, "IN-O"),
                                             "Hello", "Agent", "ag@x.com", status, (), None)
        if external:
            self.w.row("Sales Chat Message", name)["external_id"] = self.idem(CO, "WhatsApp", external)
        return name

    def doc(self, **kw):
        from types import SimpleNamespace
        values = {"type": "Outgoing", "status": "delivered", "message_id": "wamid.1", "name": "WAM-1",
                  "whatsapp_account": "WA-1"}
        values.update(kw)
        return SimpleNamespace(get=lambda k, d=None: values.get(k, d), **values)


class Receipts(Base):
    def apply(self, **kw):
        from reckon_sales_agent.conversations import wa_status
        update = wa_status.update_from_doc(self.doc(**kw))
        return bool(update) and wa_status.apply(update)

    def status(self, name):
        m = self.w.row("Sales Chat Message", name)
        return m["delivery_status"], m.get("delivery_error")

    def test_delivered_then_read_and_repeats_change_nothing(self):
        name = self.sent_message()
        self.assertTrue(self.apply(status="delivered"))
        self.assertEqual(self.status(name)[0], "Delivered")
        self.assertFalse(self.apply(status="delivered"))
        self.assertTrue(self.apply(status="read"))
        self.assertEqual(self.status(name)[0], "Read")

    def test_out_of_order_never_goes_back(self):
        name = self.sent_message()
        self.apply(status="read")
        self.assertFalse(self.apply(status="delivered"))
        self.assertFalse(self.apply(status="sent"))
        self.assertEqual(self.status(name)[0], "Read")

    def test_failure_is_plain_and_keeps_no_payload(self):
        name = self.sent_message()
        self.assertTrue(self.apply(status="failed", error_code="131047", error="Re-engagement message {secret}"))
        state, reason = self.status(name)
        self.assertEqual(state, "Failed")
        self.assertEqual(reason, "The 24-hour window is closed, send a template.")
        self.assertNotIn("secret", json.dumps(self.w.rows("Conv Audit Event"), default=str))

    def test_code_found_in_a_response_text(self):
        name = self.sent_message()
        self.apply(status="failed", response='{"error":{"code":131026,"title":"Message undeliverable"}}')
        self.assertEqual(self.status(name)[1], "The number is not on WhatsApp.")

    def test_a_late_failure_does_not_undo_a_delivery(self):
        name = self.sent_message()
        self.apply(status="delivered")
        self.assertFalse(self.apply(status="failed", error_code="131026"))
        self.assertEqual(self.status(name), ("Delivered", None))

    def test_the_record_name_also_finds_the_message(self):
        name = self.sent_message(external="WAM-1")
        self.assertTrue(self.apply(status="delivered", message_id="wamid.other"))
        self.assertEqual(self.status(name)[0], "Delivered")

    def test_another_company_cannot_touch_it(self):
        name = self.sent_message()
        self.assertFalse(self.apply(status="read", whatsapp_account="WA-2"))
        self.assertFalse(self.apply(status="read", whatsapp_account="WA-UNKNOWN"))
        self.assertFalse(self.apply(status="read", whatsapp_account=None))
        self.assertEqual(self.status(name)[0], "Sent")

    def test_incoming_unknown_status_and_unknown_message_are_ignored(self):
        name = self.sent_message()
        self.assertFalse(self.apply(type="Incoming", status="read"))
        self.assertFalse(self.apply(status="weird"))
        self.assertFalse(self.apply(status="read", message_id="nope", name="nope"))
        self.assertEqual(self.status(name)[0], "Sent")

    def test_the_hook_never_raises(self):
        from reckon_sales_agent.conversations import wa_status
        wa_status.on_whatsapp_message(self.doc(status="delivered"))
        wa_status.on_whatsapp_message(object())


class Outside(Base):
    """A message a person sent from the phone app or the provider's form shows in its conversation, once."""

    def setUp(self):
        super().setUp()
        self.w.row("Sales Conversation", self.wc).update(source_channel_ref="+8801715348123", last_channel="WhatsApp")

    def apply(self, **kw):
        from reckon_sales_agent.conversations import wa_status
        values = dict(status="sent", to="8801715348123", message="Hello from the phone", reference_doctype=None)
        values.update(kw)
        update = wa_status.update_from_doc(self.doc(**values))
        return bool(update) and wa_status.apply(update)

    def outside(self):
        return [m for m in self.w.rows("Sales Chat Message") if m.get("account_id") == "outside_inbox"]

    def test_it_is_recorded_once_as_an_agent_message_and_not_sent(self):
        self.assertTrue(self.apply())
        self.assertFalse(self.apply())
        self.assertFalse(self.apply(status="sent", message_id="wamid.1"))
        (m,) = self.outside()
        self.assertEqual((m["conversation"], m["message_type"], m["sender_type"], m["delivery_status"], m["body_text"]),
                         (self.wc, "Outgoing", "Agent", "Sent", "Hello from the phone"))
        self.assertEqual(self.w.enqueued, [])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.w.row("Sales Conversation", self.wc)["ai_mode"], "Human only")

    def test_receipts_then_move_that_message_forward_by_either_id(self):
        self.apply(message_id="", name="WAM-9")
        self.assertTrue(self.apply(status="delivered", message_id="wamid.9", name="WAM-9"))
        self.assertTrue(self.apply(status="read", message_id="wamid.9", name="WAM-9"))
        self.assertEqual(len(self.outside()), 1)
        self.assertEqual(self.outside()[0]["delivery_status"], "Read")

    def test_our_own_and_campaign_sends_are_not_copied(self):
        self.assertFalse(self.apply(reference_doctype="Sales Outreach Message"))
        self.assertEqual(self.outside(), [])

    def test_no_matching_conversation_means_nothing_is_recorded(self):
        self.assertFalse(self.apply(to="8801999999999"))
        self.w.row("Sales Conversation", self.wc)["company"] = "Other Ltd"
        self.assertFalse(self.apply())
        self.assertEqual(self.outside(), [])

    def test_a_failed_outside_message_is_not_recorded(self):
        self.assertFalse(self.apply(status="failed", error_code="131026"))
        self.assertEqual(self.outside(), [])

    def test_the_list_marks_it(self):
        import ast
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_conversations.py").read_text(encoding="utf-8")
        ast.parse(src)
        self.assertIn('"outside_inbox": r.account_id == msgs.OUTSIDE_MARKER', src)


class Templates(Base):
    def test_list_shows_the_numbers_templates_only_and_the_window(self):
        from reckon_sales_agent.conversations import wa_templates as T
        out = T.list_templates(CO, self.wc, "ag@x.com", self.templates)
        self.assertEqual([t["name"] for t in out["items"]], ["order_ready", "hello"])
        self.assertTrue(out["window_open"])
        self.assertEqual(self.templates.asked, ["WA-1"])
        old = self.conv(inbox="IN-O", assigned="ag@x.com", last_inbound_at=self.service.utcnow() - timedelta(hours=30))
        closed = T.list_templates(CO, old, "ag@x.com", self.templates)
        self.assertFalse(closed["window_open"])
        self.assertIn("approved template", closed["reason"])

    def test_no_number_says_connect_and_points_to_conversation_settings(self):
        from reckon_sales_agent.conversations import wa_templates as T
        self.assertEqual(T.NO_ACCOUNT, "Connect your WhatsApp number first (Conversation settings, WhatsApp).")
        self.assertNotIn("Integrations", T.NO_ACCOUNT)

    def test_an_expired_connection_shows_reconnect_and_no_templates(self):
        from reckon_sales_agent.conversations import wa_templates as T
        self.w.add("Sales WhatsApp Connection", "C-1", company=CO, status="Token expired", phone_number_id="1",
                   waba_id="2", whatsapp_account="WA-1")
        out = T.list_templates(CO, self.wc, "ag@x.com")
        self.assertEqual(out["items"], [])
        self.assertEqual(out["connection"], {"state": "Token expired", "reconnect": True, "own": True})
        from reckon_sales_agent.contracts.errors import ValidationFailed
        with self.assertRaises(ValidationFailed):
            T.send_template(CO, self.wc, "ag@x.com", "hello", [])

    def test_text_is_refused_when_the_window_is_closed_and_a_template_goes(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations import wa_templates as T
        old = self.conv(inbox="IN-O", assigned="ag@x.com", last_inbound_at=self.service.utcnow() - timedelta(hours=30))
        with self.assertRaises(ValidationFailed) as ctx:
            self.messages.send_reply(CO, old, "ag@x.com", "free text")
        self.assertIn("Send an approved template instead", str(ctx.exception))
        out = T.send_template(CO, old, "ag@x.com", "order_ready", '["Ana", "55"]', self.templates)
        self.assertEqual(out.status, "Queued")
        m = self.w.row("Sales Chat Message", out.message)
        self.assertEqual(m["body_text"], "Hi Ana, order 55 is ready")
        self.assertEqual(json.loads(m["template_json"])["name"], "order_ready")
        self.messages.deliver(CO, out.message)
        self.assertEqual(self.sent, [(CO, "8801700000000", "Hi Ana, order 55 is ready", "order_ready", ("Ana", "55"))])
        self.assertEqual(self.w.row("Sales Chat Message", out.message)["delivery_status"], "Sent")

    def test_template_without_values_is_sent_by_name(self):
        from reckon_sales_agent.conversations import wa_templates as T
        out = T.send_template(CO, self.wc, "ag@x.com", "hello", [], self.templates)
        self.messages.deliver(CO, out.message)
        self.assertEqual(self.sent[0][3:], ("hello", ()))

    def test_refusals(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
        from reckon_sales_agent.conversations import wa_templates as T
        for template, params in (("theirs", []), ("missing", []), ("order_ready", ["Ana"]), ("order_ready", ["Ana", " "]),
                                 ("hello", ["x"]), ("order_ready", "{oops")):
            with self.assertRaises(ValidationFailed, msg=(template, params)):
                T.send_template(CO, self.wc, "ag@x.com", template, params, self.templates)
        for user in ("view@x.com", "out@x.com"):
            with self.assertRaises(PermissionDenied):
                T.send_template(CO, self.wc, user, "hello", [], self.templates)
        web = self.conv(inbox="IN-A", assigned="ag@x.com", last_inbound_at=self.service.utcnow())
        with self.assertRaises(ValidationFailed):
            T.send_template(CO, web, "ag@x.com", "hello", [], self.templates)
        self.assertEqual(self.w.enqueued, [])

    def test_a_blocked_contact_gets_no_template(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations import wa_templates as T
        self.w.add("Conv Contact Profile", "CP-1", company=CO, prospect="P1", blocked=1)
        with self.assertRaises(ValidationFailed):
            T.send_template(CO, self.wc, "ag@x.com", "hello", [], self.templates)

    def test_an_account_of_another_company_is_never_used(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations import wa_templates as T
        self.w.row("Conv Inbox", "IN-O")["whatsapp_account"] = "WA-2"
        with self.assertRaises(ValidationFailed):
            T.list_templates(CO, self.wc, "ag@x.com", self.templates)

    def test_the_provider_adapter_returns_nothing_without_the_app(self):
        from reckon_sales_agent.providers.whatsapp_templates import FrappeWhatsAppTemplates
        self.assertEqual(FrappeWhatsAppTemplates().approved(""), [])


class Endpoints(unittest.TestCase):
    def test_the_api_has_both_functions(self):
        import ast
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_conversations_messages.py").read_text(encoding="utf-8")
        names = {n.name for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
        self.assertTrue({"list_whatsapp_templates", "send_whatsapp_template"} <= names)


if __name__ == "__main__":
    unittest.main()
