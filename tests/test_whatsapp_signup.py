"""WhatsApp Embedded Signup: one-click connection of a customer's number, kept to its own Company (no bench).

Meta's approval and a live signup are needed to test the whole flow; these checks cover the code paths we own."""
import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.agents.whatsapp_signup import ID  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"


def read(*parts):
    return APP.joinpath(*parts).read_text(encoding="utf-8")


class SignupModuleTests(unittest.TestCase):
    def test_ids_from_meta_must_look_like_ids(self):
        self.assertTrue(ID.match("123456789012345"))
        self.assertFalse(ID.match("abc"))
        self.assertFalse(ID.match(""))

    def test_a_number_of_another_company_is_refused_before_any_call_to_meta(self):
        finish = read("agents", "whatsapp_signup.py").split("def finish(")[1]
        self.assertIn('frappe.db.get_value("WhatsApp Account", {"phone_id": phone_number_id}, "name")', finish)
        self.assertIn("already connected to another Company", finish)
        self.assertLess(finish.index("already connected to another Company"), finish.index("meta.exchange_code(code)"))

    def test_every_graph_call_lives_in_the_provider_adapter(self):
        agent = read("agents", "whatsapp_signup.py")
        for needle in ("requests", "graph.facebook.com", "_get(", "oauth/access_token", "subscribed_apps"):
            self.assertNotIn(needle, agent, needle)
        provider = read("providers", "whatsapp_signup.py")
        for needle in ("oauth/access_token", "/register", "subscribed_apps", "phone_number_id"):
            self.assertIn(needle, provider, needle)

    def test_finish_registers_subscribes_stores_and_makes_the_one_inbox_in_order(self):
        finish = read("agents", "whatsapp_signup.py").split("def finish(")[1].split("\ndef ")[0]
        order = ["meta.exchange_code(code)", "meta.phone_info(", "meta.register(", "meta.subscribe(", "settings.whatsapp_account = account_name",
                 "intake.default_inbox(company, \"WhatsApp\", account_name)", "_audit("]
        positions = [finish.rindex(item) if item == "_audit(" else finish.index(item) for item in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("new_pin()", finish)

    def test_a_number_that_only_needs_a_new_token_is_not_registered_again(self):
        finish = read("agents", "whatsapp_signup.py").split("def finish(")[1].split("\ndef ")[0]
        self.assertIn('existing.get("status") == "Token expired"', finish)
        self.assertLess(finish.index('existing.get("status") == "Token expired"'), finish.index("meta.register("))

    def test_audit_rows_and_state_text_never_hold_a_token_or_pin(self):
        agent = read("agents", "whatsapp_signup.py")
        for call in [line for line in agent.splitlines() if "_audit(" in line and "def _audit" not in line]:
            self.assertNotIn("token", call.replace("whatsapp_token", ""), call)
            self.assertNotIn("pin", call.lower().replace("whatsapp", ""), call)

    def test_the_shared_account_is_never_written_by_a_company_connection(self):
        agent = read("agents", "whatsapp_signup.py")
        finish = agent.split("def finish(")[1].split("\ndef ")[0]
        self.assertIn("if other or (owner and owner != company):", finish)   # an account some other Company's settings use
        disconnect = agent.split("def disconnect(")[1].split("\ndef ")[0]
        self.assertIn('account = row.get("whatsapp_account")', disconnect)    # only the account this connection made
        self.assertIn('if settings.get("whatsapp_account") == account:', disconnect)
        self.assertNotIn("Default WhatsApp", agent)

    def test_the_account_token_is_only_written_when_the_provider_field_is_encrypted(self):
        agent = read("agents", "whatsapp_signup.py")
        self.assertIn('field_.fieldtype == "Password"', agent)
        self.assertLess(agent.index("_account_token_is_encrypted():\n        frappe.throw"), agent.index("check_ids(code, waba_id"))


class BanglaTests(unittest.TestCase):
    def test_every_sentence_a_customer_can_read_has_bangla(self):
        import csv
        import re

        have = set()
        for path in (APP / "translations").glob("*bn*.csv"):
            with path.open(encoding="utf-8", newline="") as f:
                have |= {r[0] for r in csv.reader(f) if len(r) >= 2 and r[1].strip()}
        agent, provider = read("agents", "whatsapp_signup.py"), read("providers", "whatsapp_signup.py")
        found = set(re.findall(r'\b_\(\s*"((?:[^"\\]|\\.)*)"', agent))
        found |= set(re.findall(r'SignupError\(\s*"((?:[^"\\]|\\.)*)"', provider))
        found |= set(re.findall(r'SignupError\(\s*\n?\s*"((?:[^"\\]|\\.)*)"', provider))
        js = read("reckon_sales_agent", "page", "sales_channels", "sales_channels.js")
        found |= {x for x in re.findall(r'__\("((?:[^"\\]|\\.)*)"', js) if x in ("Check now", "Disconnect", "Connect again", "Your WhatsApp number")}
        self.assertGreater(len(found), 15)
        self.assertEqual(sorted(x for x in found if x not in have), [])


class StateTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 0)

    def state(self, row, app="Unknown"):
        from reckon_sales_agent.agents.whatsapp_signup import connection_state

        return connection_state(row, app, self.NOW).code

    def test_each_state(self):
        self.assertEqual(self.state(None), "not_connected")
        self.assertEqual(self.state({"status": "Connected"}), "connected")
        self.assertEqual(self.state({"status": "Connected", "token_expires_on": self.NOW + timedelta(days=3)}), "connected")
        self.assertEqual(self.state({"status": "Connected", "token_expires_on": self.NOW - timedelta(seconds=1)}), "token_expired")
        self.assertEqual(self.state({"status": "Token expired"}), "token_expired")
        self.assertEqual(self.state({"status": "Disconnected"}), "disconnected")

    def test_waiting_for_meta_only_when_the_setting_says_not_live_and_nothing_is_connected(self):
        self.assertEqual(self.state(None, "Not live"), "waiting_for_meta")
        self.assertEqual(self.state({"status": "Disconnected"}, "Not live"), "waiting_for_meta")
        self.assertEqual(self.state({"status": "Connected"}, "Not live"), "connected")   # a working number is never hidden
        for assume_nothing in ("Unknown", "Live", None, ""):
            self.assertEqual(self.state(None, assume_nothing), "not_connected")

    def test_what_a_person_can_do_in_each_state(self):
        from reckon_sales_agent.agents.whatsapp_signup import connection_state

        flags = {c: (s.can_connect, s.can_disconnect) for c, s in (
            ("connected", connection_state({"status": "Connected"}, "Live", self.NOW)),
            ("expired", connection_state({"status": "Token expired"}, "Live", self.NOW)),
            ("disconnected", connection_state({"status": "Disconnected"}, "Live", self.NOW)),
            ("waiting", connection_state(None, "Not live", self.NOW)))}
        self.assertEqual(flags, {"connected": (False, True), "expired": (True, True), "disconnected": (True, False),
                                 "waiting": (False, False)})

    def test_a_connection_never_shows_its_token(self):
        from reckon_sales_agent.agents.whatsapp_signup import Connection

        c = Connection("Company A", "123456789", "987654321", "Connected", token="EAAB-secret-token")
        self.assertNotIn("EAAB", repr(c))
        self.assertNotIn("EAAB", str(c))


class ProviderTests(unittest.TestCase):
    def fake(self, replies):
        calls = []

        def transport(method, url, options):
            calls.append((method, url, options))
            return replies.pop(0) if replies else (200, {})
        return transport, calls

    def client(self, transport):
        from reckon_sales_agent.providers.whatsapp_signup import MetaSignup

        return MetaSignup("111222333", "app-secret", transport)

    def test_the_whole_flow_with_a_fake_transport_sends_the_token_only_in_the_header(self):
        transport, calls = self.fake([(200, {"access_token": "TOKEN-123", "expires_in": 5000}),
                                      (200, {"display_phone_number": "+880 1700-000000", "verified_name": "Karim Store"}),
                                      (200, {"success": True}), (200, {"success": True}), (200, {"success": True})])
        meta = self.client(transport)
        grant = meta.exchange_code("AQB-code-12345")
        self.assertEqual((grant.token, grant.expires_in), ("TOKEN-123", 5000))
        info = meta.phone_info(grant.token, "123456789012")
        self.assertEqual((info.display_phone, info.verified_name), ("+880 1700-000000", "Karim Store"))
        meta.register(grant.token, "123456789012", "123456")
        meta.subscribe(grant.token, "999888777666")
        meta.unsubscribe(grant.token, "999888777666")
        self.assertEqual([c[0] for c in calls], ["GET", "GET", "POST", "POST", "DELETE"])
        for _method, url, options in calls[1:]:
            self.assertTrue(url.startswith("https://graph.facebook.com/v23.0/"), url)
            self.assertNotIn("TOKEN-123", url)
            self.assertNotIn("TOKEN-123", repr(options.get("params")))
            self.assertEqual(options["headers"], {"Authorization": "Bearer TOKEN-123"})
        self.assertEqual(calls[2][2]["json"], {"messaging_product": "whatsapp", "pin": "123456"})
        self.assertNotIn("TOKEN", repr(grant))

    def test_meta_errors_become_plain_sentences_without_meta_text_or_tokens(self):
        from reckon_sales_agent.providers.whatsapp_signup import SignupError

        cases = [((400, {"error": {"code": 190, "message": "Invalid OAuth access token TOKEN-123"}}), "token"),
                 ((400, {"error": {"code": 10, "message": "x"}}), "permission"),
                 ((400, {"error": {"code": 613, "message": "x"}}), "limit"),
                 ((400, {"error": {"code": 0}}), "token"), ((400, {"error": {"code": 133016}}), "limit"),
                 ((500, {}), "server"), ((400, {"error": {"code": 100, "message": "x"}}), "bad_request"),
                 ((200, {"error": {"code": 190}}), "token")]
        for reply, kind in cases:
            transport, _ = self.fake([reply])
            with self.assertRaises(SignupError) as ctx:
                self.client(transport).subscribe("TOKEN-123", "999888777666")
            self.assertEqual(ctx.exception.kind, kind)
            self.assertNotIn("TOKEN", str(ctx.exception))
            self.assertNotIn("OAuth", str(ctx.exception))

    def test_bad_ids_and_codes_are_refused_before_a_call(self):
        from reckon_sales_agent.providers.whatsapp_signup import SignupError

        transport, calls = self.fake([])
        meta = self.client(transport)
        for call in (lambda: meta.exchange_code(""), lambda: meta.exchange_code("a b"), lambda: meta.subscribe("t", "abc"),
                     lambda: meta.register("t", "123456789", "12"), lambda: meta.phone_info("t", "../x")):
            with self.assertRaises(SignupError):
                call()
        self.assertEqual(calls, [])

    def test_the_pin_is_six_digits_and_the_app_must_be_set_up(self):
        from reckon_sales_agent.providers.whatsapp_signup import MetaSignup, SignupError, new_pin

        self.assertTrue(all(len(p) == 6 and p.isdigit() for p in (new_pin() for _ in range(50))))
        with self.assertRaises(SignupError):
            MetaSignup("", "x")

    def test_the_default_transport_refuses_any_other_host(self):
        from reckon_sales_agent.providers.whatsapp_signup import SignupError, default_transport

        with self.assertRaises(SignupError):
            default_transport("GET", "https://evil.example/v23.0/x", {})


class SignupEndpointTests(unittest.TestCase):
    def test_both_endpoints_are_for_managers_only(self):
        api = read("api_channels.py")
        for name in ("whatsapp_signup_setup", "whatsapp_signup_finish"):
            body = api.split(f"def {name}(")[1].split("\n@")[0]
            self.assertIn("_require_manager()", body, name)

    def test_the_configuration_id_is_a_vendor_setting(self):
        self.assertIn('"whatsapp_signup_config_id": "text"', read("api_channels.py"))
        doc = json.loads(read("reckon_sales_agent", "doctype", "sales_agent_platform_settings",
                              "sales_agent_platform_settings.json"))
        self.assertIn("whatsapp_signup_config_id", [f["fieldname"] for f in doc["fields"]])


class SignupPanelTests(unittest.TestCase):
    def test_no_account_yet_points_to_the_new_form_with_its_fields(self):
        js = read("reckon_sales_agent", "page", "sales_channels", "sales_channels.js")
        self.assertIn("/desk/whatsapp-account/new", js)
        for field in ("Account Name", "Token", "Phone ID", "Business ID", "App ID", "Webhook Verify Token"):
            self.assertIn(field, js, field)

    def test_account_field_is_a_link_field(self):
        js = read("reckon_sales_agent", "page", "sales_channels", "sales_channels.js")
        self.assertIn('type: "link", label: __("WhatsApp account")', js)
        self.assertIn('list="sch-link-${f.f}"', js)  # search the list, like a Frappe Link field
        api = read("api_channels.py")
        self.assertIn('if field == "whatsapp_account" and value and not frappe.db.exists("WhatsApp Account"', api)

    def test_panel_starts_the_signup_and_waits_for_both_parts(self):
        js = read("reckon_sales_agent", "page", "sales_channels", "sales_channels.js")
        self.assertIn("Connect WhatsApp with Facebook", js)
        self.assertIn("config_id: cfg.config_id", js)
        self.assertIn('data.type !== "WA_EMBEDDED_SIGNUP" || data.event !== "FINISH"', js)
        self.assertIn(r'/(^|\.)facebook\.com$/', js)  # only messages from Facebook are trusted


if __name__ == "__main__":
    unittest.main()
