"""Chat alerts are really saved, and email follows the Company's own settings."""

from __future__ import annotations

import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from reckon_sales_agent.conversations import notify

ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent"


class AlertTest(unittest.TestCase):
    def test_email_is_on_unless_switched_off(self):
        self.assertTrue(notify.emails("new_chat", {}))
        self.assertTrue(notify.emails("handoff", {"alert_email_handoff": 1}))
        self.assertFalse(notify.emails("handoff", {"alert_email_handoff": 0}))
        self.assertFalse(notify.emails(None, {}))

    def test_the_alert_is_inserted(self):
        frappe = types.ModuleType("frappe")
        frappe.db = mock.Mock()
        frappe.db.exists.return_value = True
        frappe.db.get_value.side_effect = lambda doctype, *a, **k: None if doctype == "Conv Notification Pref" else "x"
        frappe.get_doc = mock.Mock()
        frappe.log_error = mock.Mock()
        with mock.patch.dict(sys.modules, {"frappe": frappe}):
            notify.notify("Co", "a@example.com", "new_message", "CONV-1", "New message in a customer chat")
        frappe.get_doc.return_value.insert.assert_called_once_with(ignore_permissions=True)
        frappe.log_error.assert_not_called()

    def test_both_emails_are_company_settings(self):
        meta = json.loads((ROOT / "reckon_sales_agent" / "doctype" / "sales_agent_settings"
                           / "sales_agent_settings.json").read_text(encoding="utf-8"))
        fields = {f["fieldname"]: f for f in meta["fields"]}
        for name in notify.EMAIL_SETTING.values():
            self.assertEqual(fields[name]["default"], "1")
            self.assertIn(name, meta["field_order"])


class AssignmentAlertTest(unittest.TestCase):
    """Every way of giving a chat to someone tells them once, and never tells the person who did it."""

    def _assign(self, assigned_to=None, **kwargs):
        from reckon_sales_agent.conversations import permissions, service

        frappe = types.ModuleType("frappe")
        frappe.db = mock.Mock()
        frappe.get_all = mock.Mock(return_value=["a@example.com", "b@example.com", "boss@example.com"])
        conv = types.SimpleNamespace(assigned_to=assigned_to, team=None, inbox="INBOX")
        ctx = types.SimpleNamespace(role="agent", inboxes=["INBOX"])
        args = {"user": None, "team": None, **kwargs}
        with mock.patch.dict(sys.modules, {"frappe": frappe}), \
                mock.patch.object(service, "_conv", return_value=conv), \
                mock.patch.object(permissions, "user_ctx", return_value=ctx), \
                mock.patch.multiple(service, own=mock.DEFAULT, audit=mock.DEFAULT, _activity=mock.DEFAULT,
                                    _publish=mock.DEFAULT, _after_change=mock.DEFAULT, _full_name=mock.DEFAULT), \
                mock.patch.object(notify, "notify") as told:
            service.assign_internal("Co", "CONV-1", "boss@example.com", **args)
        return [(c.args[1], c.args[2]) for c in told.call_args_list]

    def test_a_person_is_told(self):
        self.assertEqual(self._assign(user="a@example.com"), [("a@example.com", "assigned")])
        self.assertEqual(self._assign(user="a@example.com", team="T"), [("a@example.com", "assigned")])
        self.assertEqual(self._assign(user="boss@example.com"), [])

    def test_a_team_is_told_when_nobody_has_the_chat(self):
        both = [("a@example.com", "assigned"), ("b@example.com", "assigned")]
        self.assertEqual(self._assign(team="T"), both)
        self.assertEqual(self._assign(team="T", assigned_to="a@example.com"), both)  # taken from a person, now the team's
        self.assertEqual(self._assign(team="T", assigned_to="a@example.com", keep_user=True), [])
        self.assertEqual(self._assign(team="T", tell_team=False), [])

    def _reassign(self, before, user="a@example.com", status="Open"):
        from reckon_sales_agent.agents import ownership

        frappe = types.ModuleType("frappe")
        frappe.db = mock.Mock()
        frappe.session = types.SimpleNamespace(user="boss@example.com")
        frappe.get_all = mock.Mock(return_value=[])
        convo = types.SimpleNamespace(name="CONV-1", assigned_to=before, status=status)
        frappe.db.get_value.side_effect = lambda doctype, *a, **k: convo if doctype == "Sales Conversation" else None
        with mock.patch.dict(sys.modules, {"frappe": frappe}), mock.patch.object(notify, "notify") as told:
            ownership.reassign("Co", "P-1", user)
        return [c.args[1] for c in told.call_args_list]

    def test_a_reassigned_lead_brings_its_open_chat(self):
        self.assertEqual(self._reassign(None), ["a@example.com"])
        self.assertEqual(self._reassign("a@example.com"), [])  # had it already
        self.assertEqual(self._reassign(None, user="boss@example.com"), [])
        self.assertEqual(self._reassign(None, status="Resolved"), [])


if __name__ == "__main__":
    unittest.main()
