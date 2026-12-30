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


if __name__ == "__main__":
    unittest.main()
