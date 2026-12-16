"""ES2: one shared Meta app, many Companies' WhatsApp numbers. Every inbound message goes to its own Company or nowhere."""
import json
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

SHARED, ES_A, ES_B = "Default WhatsApp - RTL", "WA-ES-A", "WA-ES-B"
RTL, CO_A, CO_B = "Reckon Technologies Ltd.", "Acme Ltd", "Other Ltd"


def payload(*entries):
    return {"object": "whatsapp_business_account", "entry": [
        {"id": waba, "changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": phone,
                                                                              "display_phone_number": "8801700000000"},
                                                                  "messages": [{"from": "88017", "text": {"body": "SECRET BODY"}}]}}
                                 for phone in phones]} for waba, phones in entries]}


class Pure(unittest.TestCase):
    def test_several_entries_and_changes_in_one_post(self):
        from reckon_sales_agent.conversations.wa_routing import Target, extract_targets
        got = extract_targets(payload(("W1", ["P1", "P2"]), ("W2", ["P3"]), ("W1", ["P1"])))
        self.assertEqual(got, [Target("W1", "P1"), Target("W1", "P2"), Target("W2", "P3")])

    def test_odd_shapes_are_ignored(self):
        from reckon_sales_agent.conversations.wa_routing import extract_targets
        for bad in (None, [], "x", {"entry": "no"}, {"entry": [1, {"id": 5, "changes": "no"}]},
                    {"entry": [{"id": "W", "changes": [{"field": "other", "value": {"metadata": {"phone_number_id": "P"}}}]}]},
                    {"entry": [{"id": "bad id!", "changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": "<x>"}}}]}]}):
            self.assertEqual(extract_targets(bad), [])

    def test_a_log_label_is_short_and_has_no_full_id(self):
        from reckon_sales_agent.conversations.wa_routing import label
        text = label("1234567890123456")
        self.assertTrue(text.startswith("…3456 #"))
        self.assertNotIn("1234567890", text)


class Base(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        import frappe
        self.frappe = frappe
        frappe.local = types.SimpleNamespace()
        self.logged = []
        frappe.log_error = lambda title=None, message=None, **k: self.logged.append((title, message))
        w = self.w
        w.add("Company", RTL)
        w.add("Sales Agent Settings", RTL, company=RTL, kill_switch=0, whatsapp_account=SHARED)
        w.row("Sales Agent Settings", CO_A)["whatsapp_account"] = ES_A
        w.row("Sales Agent Settings", CO_B)["whatsapp_account"] = ES_B
        w.add("WhatsApp Account", SHARED, phone_id="PH-SHARED", business_id="W-SHARED")
        w.add("WhatsApp Account", ES_A, phone_id="PH-A", business_id="W-A")
        w.add("WhatsApp Account", ES_B, phone_id="PH-B", business_id="W-B")
        from reckon_sales_agent.conversations import wa_routing
        self.R = wa_routing

    def doc(self, account, **kw):
        values = {"whatsapp_account": account, "type": "Incoming", **kw}
        return types.SimpleNamespace(get=lambda k, d=None: values.get(k, d))


class Routing(Base):
    def test_each_number_goes_to_its_own_company_side_by_side_with_the_shared_one(self):
        routed, dropped = self.R.route_payload(payload(("W-SHARED", ["PH-SHARED"]), ("W-A", ["PH-A"]), ("W-B", ["PH-B"])))
        self.assertEqual([c for _t, c in routed], [RTL, CO_A, CO_B])
        self.assertEqual(dropped, 0)

    def test_an_unknown_id_is_dropped_and_logged_without_the_body_or_the_full_id(self):
        routed, dropped = self.R.route_payload(payload(("W-ZZZ", ["PH-NOBODY-123456"]), ("W-A", ["PH-A"])))
        self.assertEqual([c for _t, c in routed], [CO_A])
        self.assertEqual(dropped, 1)
        text = json.dumps(self.logged, ensure_ascii=False)
        self.assertIn("unknown_account", text)
        self.assertIn("…3456", text)
        for leak in ("SECRET BODY", "PH-NOBODY", "88017"):
            self.assertNotIn(leak, text)

    def test_the_phone_and_the_waba_must_agree(self):
        routed, dropped = self.R.route_payload(payload(("W-B", ["PH-A"])))   # A's number claimed under B's WABA
        self.assertEqual((routed, dropped), ([], 1))

    def test_a_waba_alone_finds_its_one_account(self):
        self.assertEqual(self.R.company_for_target(self.R.Target("W-A", None)), CO_A)
        self.assertIsNone(self.R.company_for_target(self.R.Target(None, None)))

    def test_two_companies_sharing_one_account_file_nothing(self):
        self.w.row("Sales Agent Settings", CO_B)["whatsapp_account"] = ES_A
        self.assertIsNone(self.R.company_for_account(ES_A))
        self.assertEqual(self.R.route_payload(payload(("W-A", ["PH-A"])))[0], [])

    def test_two_accounts_with_one_phone_id_are_not_guessed(self):
        self.w.add("WhatsApp Account", "WA-DUP", phone_id="PH-A", business_id="W-A")
        self.assertIsNone(self.R.account_for("W-A", "PH-A"))


class ForRecords(Base):
    def test_the_shared_account_still_files_into_reckon_technologies(self):
        self.assertEqual(self.R.company_for_doc(self.doc(SHARED)), RTL)

    def test_a_es_account_never_files_into_another_company(self):
        self.assertEqual(self.R.company_for_doc(self.doc(ES_A)), CO_A)
        self.assertEqual(self.R.company_for_doc(self.doc(ES_B)), CO_B)
        self.assertIsNone(self.R.company_for_doc(self.doc("WA-UNKNOWN")))
        self.assertIsNone(self.R.company_for_doc(self.doc(None)))

    def test_with_the_request_known_the_account_must_be_named_in_it(self):
        self.frappe.local.rsa_wa_targets = self.R.extract_targets(payload(("W-A", ["PH-A"]), ("W-SHARED", ["PH-SHARED"])))
        self.assertEqual(self.R.company_for_doc(self.doc(ES_A)), CO_A)
        self.assertEqual(self.R.company_for_doc(self.doc(SHARED)), RTL)
        self.assertIsNone(self.R.company_for_doc(self.doc(ES_B)))   # B is not in this POST: a mismatch is dropped
        self.assertIn("account_mismatch", json.dumps(self.logged))

    def test_a_record_without_an_account_uses_the_request_only_when_it_is_unambiguous(self):
        self.frappe.local.rsa_wa_targets = self.R.extract_targets(payload(("W-B", ["PH-B"])))
        self.assertEqual(self.R.company_for_doc(self.doc(None)), CO_B)
        self.frappe.local.rsa_wa_targets = self.R.extract_targets(payload(("W-A", ["PH-A"]), ("W-B", ["PH-B"])))
        self.assertIsNone(self.R.company_for_doc(self.doc(None)))

    def test_receipts_find_only_their_own_companys_message(self):
        from reckon_sales_agent.conversations import wa_status
        update = wa_status.WaUpdate(ES_B, ("wamid.1",), "Delivered")
        self.assertFalse(wa_status.apply(update))   # nothing of Company B's has that id
        self.assertFalse(wa_status.apply(wa_status.WaUpdate("WA-UNKNOWN", ("wamid.1",), "Delivered")))


class Hook(Base):
    def test_the_hook_notes_ids_only_for_the_webhook_post_and_never_raises(self):
        from reckon_sales_agent.conversations.channels.whatsapp import WEBHOOK_PATH
        body = json.dumps(payload(("W-A", ["PH-A"]))).encode()
        self.frappe.local.request = types.SimpleNamespace(method="POST", path=WEBHOOK_PATH + "/", get_data=lambda: body)
        self.R.note_webhook_targets()
        self.assertEqual([t.phone_id for t in self.frappe.local.rsa_wa_targets], ["PH-A"])
        self.frappe.local.rsa_wa_targets = None
        self.frappe.local.request = types.SimpleNamespace(method="GET", path=WEBHOOK_PATH, get_data=lambda: body)
        self.R.note_webhook_targets()
        self.assertIsNone(self.frappe.local.rsa_wa_targets)
        self.frappe.local.request = types.SimpleNamespace(method="POST", path=WEBHOOK_PATH, get_data=lambda: b"{not json")
        self.R.note_webhook_targets()
        self.assertEqual(self.frappe.local.rsa_wa_targets, [])


if __name__ == "__main__":
    unittest.main()
