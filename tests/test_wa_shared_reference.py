"""A conversation reply through the shared WhatsApp account must not point at an outreach record that does not exist."""

from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

_frappe = types.ModuleType("frappe")
_utils = types.ModuleType("frappe.utils")
_utils.add_days = _utils.nowdate = lambda *args: None
_frappe.utils = _utils
with mock.patch.dict(sys.modules, {"frappe": _frappe, "frappe.utils": _utils}):  # import only; each test sets its own
    from reckon_sales_agent.conversations import wa_status
    from reckon_sales_agent.providers import channels


class Message(types.SimpleNamespace):
    def get(self, key, default=None):
        return getattr(self, key, default)


def send(name, existing=()):
    made = []
    frappe = types.ModuleType("frappe")
    frappe.get_installed_apps = lambda: ["frappe_whatsapp"]
    frappe.db = types.SimpleNamespace(table_exists=lambda t: False, exists=lambda doctype, n: n if n in existing else None)

    def get_doc(values):
        made.append(values)
        doc = types.SimpleNamespace(name="WA-1", flags=types.SimpleNamespace(), seen=[],
                                    get=lambda key: "wamid.1" if key == "message_id" else None)
        doc.insert = lambda ignore_permissions=False: values.update(
            {"_marked_at_insert": getattr(doc.flags, "rsa_own_send", False)})
        return doc

    frappe.get_doc = get_doc
    usage = types.ModuleType("reckon_sales_agent.usage")
    usage.get_settings = lambda company: {"whatsapp_account": "Acme WhatsApp"}
    message = Message(name=name, company="Acme", recipient="+8801700000000", body="Hello", whatsapp_template=None,
                      whatsapp_params=None)
    with mock.patch.dict(sys.modules, {"reckon_sales_agent.usage": usage}), mock.patch.object(channels, "frappe", frappe), \
            mock.patch.object(channels, "html_to_text", lambda text: text):
        result = channels._whatsapp(message, {})
    return made[0], result


class ReferenceTests(unittest.TestCase):
    def test_a_conversation_reply_has_no_reference(self):
        for name in (None, "conv"):
            values, result = send(name)
            self.assertNotIn("reference_name", values)
            self.assertNotIn("reference_doctype", values)
            self.assertEqual(result.provider_message_id, "wamid.1")

    def test_the_reply_is_marked_as_ours_before_it_is_inserted(self):
        values, _ = send(None)
        self.assertTrue(values["_marked_at_insert"])

    def test_the_receipt_hook_knows_its_own_reply(self):
        class Doc(dict):
            flags: dict = {}

        record = Doc(type="Outgoing", status="Success", message_id="wamid.1", name="WA-1", to="8801700000000",
                     message="Hello", whatsapp_account="Acme WhatsApp")
        self.assertFalse(wa_status.update_from_doc(record).ours)  # sent from somewhere else
        record.flags = {"rsa_own_send": True}
        self.assertTrue(wa_status.update_from_doc(record).ours)

    def test_an_outreach_message_is_still_referenced(self):
        values, _ = send("OUT-1", existing=("OUT-1",))
        self.assertEqual(values["reference_doctype"], "Sales Outreach Message")
        self.assertEqual(values["reference_name"], "OUT-1")


if __name__ == "__main__":
    unittest.main()
