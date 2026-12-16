"""ES3: each Company sends with its OWN WhatsApp token and number and reads its OWN templates (fakes only)."""
import json
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

RTL, CO_A, CO_B = "Reckon Technologies Ltd.", "Acme Ltd", "Other Ltd"
TOK_A, TOK_B = "TOKEN-AAAA-SECRET", "TOKEN-BBBB-SECRET"


class Transport:
    """A fake of the Graph API. ``replies`` maps a url fragment to (status, body)."""

    def __init__(self):
        self.calls, self.replies, self.queue = [], {}, []

    def __call__(self, method, url, options):
        self.calls.append((method, url, options))
        if self.queue:
            return self.queue.pop(0)
        for fragment, answer in self.replies.items():
            if fragment in url:
                return answer
        return 200, {"messages": [{"id": "wamid.NEW"}]}


def template_page(*names, after=None):
    body = {"data": [{"name": n, "status": "APPROVED", "category": "UTILITY", "language": "en",
                      "components": [{"type": "BODY", "text": f"Hi {{{{1}}}} from {n}"}]} for n in names]}
    if after:
        body["paging"] = {"cursors": {"after": after}, "next": "x"}
    return 200, body


class Pure(unittest.TestCase):
    def test_version_comes_from_config_and_bad_values_fall_back(self):
        from reckon_sales_agent.providers.whatsapp_cloud import graph_version
        from reckon_sales_agent.providers.whatsapp_signup import VERSION
        self.assertEqual(graph_version("v26.0"), "v26.0")
        self.assertEqual(graph_version("../evil"), VERSION)
        self.assertEqual(graph_version(None), VERSION)

    def test_payloads(self):
        from reckon_sales_agent.providers.whatsapp_cloud import template_payload, text_payload
        self.assertEqual(text_payload("+880 17-000", "Hi")["to"], "88017000")
        t = template_payload("+88017", "order", "bn", ("Ana", "5"))["template"]
        self.assertEqual((t["name"], t["language"]["code"]), ("order", "bn"))
        self.assertEqual([p["text"] for p in t["components"][0]["parameters"]], ["Ana", "5"])
        self.assertNotIn("components", template_payload("88", "hello", "en")["template"])


class Base(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        import frappe
        self.frappe = frappe
        frappe.local = types.SimpleNamespace()
        frappe.conf = {}
        self.logged = []
        frappe.log_error = lambda title=None, message=None, **k: self.logged.append((title, message))
        w = self.w
        w.add("Company", RTL)
        w.add("Sales Agent Settings", RTL, company=RTL, kill_switch=0, whatsapp_account="Default WhatsApp - RTL")
        for company, account, status, phone, waba in ((CO_A, "WA-A", "Connected", "11111111", "22222222"),
                                                      (CO_B, "WA-B", "Connected", "33333333", "44444444")):
            w.row("Sales Agent Settings", company)["whatsapp_account"] = account
            w.add("WhatsApp Account", account, phone_id=phone, business_id=waba)
            w.add("Sales WhatsApp Connection", f"C-{account}", company=company, status=status, phone_number_id=phone,
                  waba_id=waba, whatsapp_account=account)
        from reckon_sales_agent.agents import whatsapp_signup
        tokens = {"WA-A": TOK_A, "WA-B": TOK_B}

        def connection_for_account(account):
            rows = [r for r in w.rows("Sales WhatsApp Connection") if r["whatsapp_account"] == account and r["status"] == "Connected"]
            if len(rows) != 1:
                return None
            r = rows[0]
            return whatsapp_signup.Connection(r["company"], r["phone_number_id"], r["waba_id"], r["status"], tokens[account])
        self._orig = whatsapp_signup.connection_for_account
        whatsapp_signup.connection_for_account = connection_for_account
        self.addCleanup(setattr, whatsapp_signup, "connection_for_account", self._orig)
        from reckon_sales_agent.conversations import wa_connection
        from reckon_sales_agent.providers.whatsapp_cloud import WhatsAppCloud
        self.C = wa_connection
        self.t = Transport()
        self.client = WhatsAppCloud(self.t, "v25.0")

    def conn_row(self, company):
        return next(r for r in self.w.rows("Sales WhatsApp Connection") if r["company"] == company)


class Sending(Base):
    def test_each_company_sends_with_its_own_token_and_number(self):
        self.assertEqual(self.C.send(CO_A, "+8801700000001", "Hello", None, client=self.client), "wamid.NEW")
        self.C.send(CO_B, "+8801700000002", "Hello", None, client=self.client)
        (_, url_a, opt_a), (_, url_b, opt_b) = self.t.calls
        self.assertTrue(url_a.startswith("https://graph.facebook.com/v25.0/11111111/messages"))
        self.assertTrue(url_b.startswith("https://graph.facebook.com/v25.0/33333333/messages"))
        self.assertEqual(opt_a["headers"]["Authorization"], f"Bearer {TOK_A}")
        self.assertEqual(opt_b["headers"]["Authorization"], f"Bearer {TOK_B}")
        for url in (url_a, url_b):
            self.assertNotIn("TOKEN", url)
        self.assertEqual(opt_a["json"]["to"], "8801700000001")

    def test_a_template_goes_with_its_language_and_values(self):
        self.C.send(CO_A, "+88017", "x", "order", ("Ana",), "bn", client=self.client)
        body = self.t.calls[0][2]["json"]
        self.assertEqual((body["type"], body["template"]["name"], body["template"]["language"]["code"]),
                         ("template", "order", "bn"))

    def test_the_shared_company_keeps_the_shared_path(self):
        from reckon_sales_agent.conversations.channels import whatsapp
        self.assertEqual(self.C.route_for(RTL).kind, self.C.SHARED)
        seen = []
        original = whatsapp.shared_send
        whatsapp.shared_send = lambda *a: seen.append(a) or "shared-id"
        self.addCleanup(setattr, whatsapp, "shared_send", original)
        self.assertEqual(whatsapp.default_send(RTL, "88017", "Hi", None), "shared-id")
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.t.calls, [])

    def test_graph_190_marks_token_expired_once_and_is_never_retried(self):
        from reckon_sales_agent.conversations.errors import ChannelError
        self.t.replies["/11111111/messages"] = (401, {"error": {"code": 190, "message": "Bearer " + TOK_A}})
        with self.assertRaises(ChannelError) as ctx:
            self.C.send(CO_A, "88017", "Hi", None, client=self.client)
        self.assertEqual(ctx.exception.message_for_user, self.C.RECONNECT)
        self.assertNotIn("TOKEN", ctx.exception.message_for_user)
        self.assertEqual(self.conn_row(CO_A)["status"], "Token expired")
        self.assertEqual(self.conn_row(CO_B)["status"], "Connected")
        calls = len(self.t.calls)
        for _ in range(3):
            with self.assertRaises(ChannelError):
                self.C.send(CO_A, "88017", "Hi", None, client=self.client)
        self.assertEqual(len(self.t.calls), calls)           # no loop: it does not even call Meta again
        self.C.send(CO_B, "88017", "Hi", None, client=self.client)   # B is unaffected

    def test_error_0_also_means_expired(self):
        from reckon_sales_agent.conversations.errors import ChannelError
        self.t.replies["/33333333/messages"] = (400, {"error": {"code": 0}})
        with self.assertRaises(ChannelError):
            self.C.send(CO_B, "88017", "Hi", None, client=self.client)
        self.assertEqual(self.conn_row(CO_B)["status"], "Token expired")

    def test_an_expired_company_never_falls_back_to_the_shared_account(self):
        from reckon_sales_agent.conversations.channels import whatsapp
        from reckon_sales_agent.conversations.errors import ChannelError
        self.conn_row(CO_A)["status"] = "Token expired"
        original = whatsapp.shared_send
        whatsapp.shared_send = lambda *a: self.fail("fell back to the shared account")
        self.addCleanup(setattr, whatsapp, "shared_send", original)
        with self.assertRaises(ChannelError):
            whatsapp.default_send(CO_A, "88017", "Hi", None)
        self.assertEqual(self.C.connection_info(CO_A), {"state": "Token expired", "reconnect": True, "own": True})

    def test_other_errors_are_plain_and_do_not_expire_the_connection(self):
        from reckon_sales_agent.conversations.errors import ChannelError
        self.t.replies["/11111111/messages"] = (400, {"error": {"code": 131047, "message": "secret text"}})
        with self.assertRaises(ChannelError) as ctx:
            self.C.send(CO_A, "88017", "Hi", None, client=self.client)
        self.assertEqual(ctx.exception.message_for_user, "The 24-hour window is closed, send a template.")
        self.assertEqual(self.conn_row(CO_A)["status"], "Connected")

    def test_connection_info_values(self):
        self.assertEqual(self.C.connection_info(RTL), {"state": "Shared", "reconnect": False, "own": False})
        self.assertEqual(self.C.connection_info(CO_A), {"state": "Connected", "reconnect": False, "own": True})
        self.conn_row(CO_B)["status"] = "Disconnected"
        self.assertTrue(self.C.connection_info(CO_B)["reconnect"])

    def test_a_connection_that_names_another_companys_account_is_not_used(self):
        self.conn_row(CO_A)["whatsapp_account"] = "WA-B"      # A's row points at B's account
        self.assertEqual(self.C.route_for(CO_A).kind, "Token expired")


class Templates(Base):
    def test_each_company_reads_its_own_waba_and_the_list_is_cached(self):
        self.t.replies["/22222222/message_templates"] = template_page("a_one", "a_two")
        self.t.replies["/44444444/message_templates"] = template_page("b_only")
        a = self.C.refresh_templates(CO_A, self.client)
        b = self.C.refresh_templates(CO_B, self.client)
        self.assertEqual([t.name for t in a], ["a_one", "a_two"])
        self.assertEqual([t.name for t in b], ["b_only"])
        self.assertEqual(a[0].params, 1)
        urls = [c[1] for c in self.t.calls]
        self.assertTrue(urls[0].startswith("https://graph.facebook.com/v25.0/22222222/message_templates"))
        self.assertEqual(self.t.calls[0][2]["headers"]["Authorization"], f"Bearer {TOK_A}")
        self.assertEqual(self.t.calls[1][2]["headers"]["Authorization"], f"Bearer {TOK_B}")
        before = len(self.t.calls)
        source = self.C.CompanyTemplates(CO_A, self.client)
        self.assertEqual([t.name for t in source.approved("WA-A")], ["a_one", "a_two"])
        self.assertEqual(len(self.t.calls), before)           # served from the cache

    def test_paging_is_followed(self):
        self.t.queue = [template_page("p1", after="CUR"), template_page("p2")]
        out = self.C.refresh_templates(CO_A, self.client)
        self.assertEqual([t.name for t in out], ["p1", "p2"])
        self.assertEqual(self.t.calls[1][2]["params"]["after"], "CUR")

    def test_a_status_event_forgets_only_that_wabas_company(self):
        self.t.replies["/22222222/message_templates"] = template_page("a_one")
        self.t.replies["/44444444/message_templates"] = template_page("b_one")
        self.C.refresh_templates(CO_A, self.client)
        self.C.refresh_templates(CO_B, self.client)
        event = {"entry": [{"id": "22222222", "changes": [{"field": "message_template_status_update",
                                                          "value": {"event": "REJECTED", "message_template_name": "a_one"}}]}]}
        self.assertEqual(self.C.on_template_event(event), 1)
        self.assertIsNone(self.C._cache_get(CO_A) or None)
        self.assertEqual([t.name for t in self.C._cache_get(CO_B)], ["b_one"])
        self.t.replies["/22222222/message_templates"] = template_page()   # now nothing is approved
        self.assertEqual(self.C.CompanyTemplates(CO_A, self.client).approved("WA-A"), [])

    def test_an_event_for_an_unknown_waba_is_dropped_without_the_body(self):
        event = {"entry": [{"id": "99999999", "changes": [{"field": "message_template_status_update",
                                                          "value": {"message_template_name": "SECRET-NAME"}}]}]}
        self.assertEqual(self.C.on_template_event(event), 0)
        text = json.dumps(self.logged, ensure_ascii=False)
        self.assertIn("unknown_waba", text)
        self.assertNotIn("SECRET-NAME", text)
        self.assertNotIn("99999999", text)

    def test_an_expired_company_cannot_read_templates(self):
        from reckon_sales_agent.conversations.errors import ChannelError
        self.conn_row(CO_A)["status"] = "Token expired"
        with self.assertRaises(ChannelError):
            self.C.CompanyTemplates(CO_A).approved("WA-A")


class Receipts(Base):
    def test_statuses_in_a_post_reach_the_owning_company_only(self):
        from reckon_sales_agent.conversations import wa_routing, wa_status
        w = self.w
        w.add("Sales Prospect", "P1", company=CO_A, business_name="V", email=None, phone=None)
        w.add("Sales Prospect", "P2", company=CO_B, business_name="V", email=None, phone=None)
        from reckon_sales_agent.conversations.intake import idem_key
        w.add("Sales Chat Message", "M-A", company=CO_A, message_type="Outgoing", delivery_status="Sent", conversation="SC-A",
              external_id=idem_key(CO_A, "WhatsApp", "wamid.X"))
        w.add("Sales Chat Message", "M-B", company=CO_B, message_type="Outgoing", delivery_status="Sent", conversation="SC-B",
              external_id=idem_key(CO_B, "WhatsApp", "wamid.X"))
        w.add("Sales Conversation", "SC-A", company=CO_A, inbox="IN-A")
        w.add("Sales Conversation", "SC-B", company=CO_B, inbox="IN-B")
        payload = {"entry": [{"id": "22222222", "changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": "11111111"}, "statuses": [
                {"id": "wamid.X", "status": "delivered"}, {"id": "wamid.X", "status": "read"}]}}]}]}
        self.assertEqual(wa_routing.apply_statuses(payload), 2)
        self.assertEqual(w.row("Sales Chat Message", "M-A")["delivery_status"], "Read")
        self.assertEqual(w.row("Sales Chat Message", "M-B")["delivery_status"], "Sent")   # same wamid, other Company
        failed = {"entry": [{"id": "22222222", "changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": "11111111"}, "statuses": [{"id": "wamid.Y", "status": "failed",
                                                                       "errors": [{"code": 131026, "title": "x"}]}]}}]}]}
        w.add("Sales Chat Message", "M-A2", company=CO_A, message_type="Outgoing", delivery_status="Sent", conversation="SC-A",
              external_id=idem_key(CO_A, "WhatsApp", "wamid.Y"))
        wa_routing.apply_statuses(failed)
        self.assertEqual(w.row("Sales Chat Message", "M-A2")["delivery_error"], "The number is not on WhatsApp.")
        unknown = {"entry": [{"id": "1", "changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": "5555"}, "statuses": [{"id": "wamid.X", "status": "read"}]}}]}]}
        self.assertEqual(wa_routing.apply_statuses(unknown), 0)
        self.assertEqual(len(wa_status.updates_from_payload(payload)), 2)


if __name__ == "__main__":
    unittest.main()
