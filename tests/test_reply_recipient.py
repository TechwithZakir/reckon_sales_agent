"""A reply always has someone to go to, and a customer is never answered by two assistants."""

from __future__ import annotations

import importlib
import sys
import types
import unittest
from unittest import mock

from reckon_sales_agent.agents import chat


def fake_frappe(**db):
    frappe = types.ModuleType("frappe")
    frappe.db = mock.Mock(**db)
    frappe.ValidationError = type("ValidationError", (Exception,), {})
    frappe.PermissionError = type("PermissionError", (Exception,), {})
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    frappe._ = str
    frappe.utils = types.ModuleType("frappe.utils")
    frappe.utils.__getattr__ = lambda name: mock.Mock()
    frappe.get_doc = mock.Mock(return_value=types.SimpleNamespace(company="Co"))
    return frappe


class LastChatTest(unittest.TestCase):
    def test_our_own_notes_are_not_the_customers_message(self):
        frappe = fake_frappe()
        frappe.db.get_value.return_value = None
        with mock.patch.dict(sys.modules, {"frappe": frappe}):
            self.assertIsNone(chat.last_chat("P-1"))
        self.assertEqual(frappe.db.get_value.call_args.args[1]["contact_id"], ["is", "set"])


class OneAssistantTest(unittest.TestCase):
    def _answers(self, enabled=True, conversation="CONV-1", mode="Auto reply"):
        values = {"Sales Chat Message": conversation, "Sales Conversation": "INBOX", "Conv Inbox": mode}
        frappe = fake_frappe()
        frappe.db.exists.return_value = enabled
        frappe.db.get_value.side_effect = lambda doctype, *a, **k: values[doctype]
        with mock.patch.dict(sys.modules, {"frappe": frappe}):
            return chat.inbox_assistant_answers("Co", "P-1")

    def test_who_answers(self):
        self.assertTrue(self._answers())
        self.assertTrue(self._answers(mode="Draft for approval"))
        self.assertFalse(self._answers(mode="Off"))
        self.assertFalse(self._answers(enabled=False))
        self.assertFalse(self._answers(conversation=None))  # an email thread: the older drafts still work

    def _auto_draft(self, inbox_answers):
        from reckon_sales_agent.agents import conversations, omni

        frappe = fake_frappe()
        frappe.db.exists.return_value = False
        usage = types.ModuleType("reckon_sales_agent.usage")
        usage.get_settings = lambda company: {"chat_auto_answer": 1}
        with mock.patch.dict(sys.modules, {"frappe": frappe, "reckon_sales_agent.usage": usage}), \
                mock.patch.object(conversations, "mode_for", return_value="Autopilot"), \
                mock.patch.object(chat, "inbox_assistant_answers", return_value=inbox_answers), \
                mock.patch.object(omni, "draft_reply", return_value="MSG-1") as draft:
            return chat.auto_draft("P-1"), draft.called

    def test_only_one_of_them_replies(self):
        self.assertEqual(self._auto_draft(True), (None, False))
        self.assertEqual(self._auto_draft(False), ("MSG-1", True))


class NoRecipientTest(unittest.TestCase):
    def test_it_fails_once_and_is_never_sent(self):
        frappe = fake_frappe()
        row = types.SimpleNamespace(status="Active", end_date=None, do_not_contact=0, email=None, phone="+880100",
                                    website=None)
        frappe.get_doc = mock.Mock(return_value=row)
        message = mock.Mock(company="Co", recipient=None)
        message.name = "MSG-1"
        message.get = {"is_reply": 1, "channel": "WhatsApp"}.get
        clean = {n: m for n, m in sys.modules.items() if not n.startswith("reckon_sales_agent.")}
        with mock.patch.dict(sys.modules, {**clean, "frappe": frappe, "frappe.utils": frappe.utils}, clear=True):
            engine = importlib.import_module("reckon_sales_agent.campaigns.engine")
            with mock.patch.object(engine, "get_settings", return_value=types.SimpleNamespace(kill_switch=0)), \
                    mock.patch.object(engine, "is_suppressed", return_value=False), \
                    mock.patch.object(engine, "reachability", return_value=(True, "ok", "+880100")), \
                    mock.patch.object(engine, "record_event"), mock.patch.object(engine, "send") as send:
                self.assertFalse(engine.send_message(message))
        send.assert_not_called()
        self.assertEqual(message.db_set.call_args.args[0]["status"], "Failed")


if __name__ == "__main__":
    unittest.main()
