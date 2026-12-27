"""ES4: security and isolation tests for per-Company WhatsApp (Embedded Signup). Owner: CA5.

Fakes only: an in-memory ``frappe`` (tests/conv_ca1_support.py) and a fake Meta transport. No real Meta call is made and no
WhatsApp message is sent. What this proves is the logic we own (who is routed where, what is refused, what is written, what
is never written). It does not prove encryption at rest, database unique indexes, or Meta's own behaviour; those need the
sandbox acceptance run (docs/conversation-agent/whatsapp-embedded-signup.md, section 8).
"""
import hashlib
import hmac
import json
import re
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"
SHARED, RTL = "Default WhatsApp - RTL", "Reckon Technologies Ltd."
CO_A, CO_B = "Acme Ltd", "Other Ltd"
PH_A, WABA_A, PH_B, WABA_B = "100000000000001", "200000000000001", "100000000000002", "200000000000002"
PH_SHARED, WABA_SHARED = "545928955268142", "300000000000001"
TOKEN_A, TOKEN_B = "EAAB-fake-token-for-acme-0123", "EAAB-fake-token-for-other-456"
APP_SECRET, VERIFY = "fake-app-secret-value-09876", "fake-verify-token-value-5555"
CODE_A, CODE_B = "code-for-acme-0001", "code-for-other-0002"
BODY = "SECRET CUSTOMER BODY"


def read(*parts):
    return APP.joinpath(*parts).read_text(encoding="utf-8")


class FakeMeta:
    """The transport MetaSignup talks to. Records every call; the reply per code is set by the test."""

    def __init__(self):
        self.calls = []
        self.by_code = {CODE_A: (TOKEN_A, PH_A, "Acme Shop", "+880 1700-000001"),
                        CODE_B: (TOKEN_B, PH_B, "Other Shop", "+880 1700-000002")}
        self.owns = {}          # token -> set of phone number ids and WABA ids that token may use (Meta's own rule)
        self.fail = {}          # path fragment -> (status, body)
        self.token_ok = True    # False: every call with a token answers code 190

    def __call__(self, method, url, options):
        self.calls.append((method, url, dict(options.get("params") or {}), dict(options.get("json") or {}),
                           dict(options.get("headers") or {})))
        for fragment, answer in self.fail.items():
            if fragment in url:
                return answer
        if "oauth/access_token" in url:
            code = (options.get("params") or {}).get("code")
            if code not in self.by_code:
                return 400, {"error": {"code": 100, "message": f"bad code {code} for token {TOKEN_A}"}}
            token = self.by_code[code][0]
            self.owns.setdefault(token, set()).add(self.by_code[code][1])
            return 200, {"access_token": token, "token_type": "bearer"}
        auth = (options.get("headers") or {}).get("Authorization", "")
        if not self.token_ok and auth:
            return 400, {"error": {"code": 190, "message": f"token {auth} has expired"}}
        target = re.sub(r"^https://graph\.facebook\.com/v[\d.]+/", "", url).split("/", 1)[0]
        known = {PH_A, PH_B, WABA_A, WABA_B}
        if auth and target in known and target not in self._allowed(auth, target):
            return 403, {"error": {"code": 200, "message": f"{auth} may not use {target}"}}
        if method == "GET" and url.rsplit("/", 1)[-1] in (PH_A, PH_B):
            who = [v for v in self.by_code.values() if v[1] == url.rsplit("/", 1)[-1]][0]
            return 200, {"display_phone_number": who[3], "verified_name": who[2], "quality_rating": "GREEN"}
        return 200, {"success": True}

    def _allowed(self, auth, target):
        token = auth.replace("Bearer ", "")
        granted = self.owns.get(token, set())
        wabas = {PH_A: WABA_A, PH_B: WABA_B}
        return granted | {wabas[p] for p in granted if p in wabas}

    def registered_pins(self):
        return [c[3].get("pin") for c in self.calls if c[1].endswith("/register")]


def signed(body: bytes, secret=APP_SECRET):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        import frappe
        self.frappe = frappe
        frappe.local = types.SimpleNamespace(response={}, site="test.local")
        self.logged = []
        frappe.log_error = lambda title=None, message=None, **k: self.logged.append((title, message))
        frappe.AuthenticationError = type("AuthenticationError", (frappe.ValidationError,), {})
        frappe.get_installed_apps = lambda: ["frappe", "frappe_whatsapp", "reckon_sales_agent"]
        frappe.get_meta = lambda doctype: types.SimpleNamespace(
            has_field=lambda f: True,
            get_field=lambda f: types.SimpleNamespace(fieldtype="Password") if (doctype, f) == ("WhatsApp Account", "token") else None)
        password = types.ModuleType("frappe.utils.password")
        password.get_decrypted_password = lambda doctype, name, field, raise_exception=True: (
            self.w.tables.get(doctype, {}).get(name, {}).get(field) or "")
        sys.modules["frappe.utils.password"] = password
        self.addCleanup(lambda: sys.modules.pop("frappe.utils.password", None))
        frappe.utils.password = password

        w = self.w
        w.add("Company", RTL)
        w.add("Sales Agent Settings", RTL, company=RTL, kill_switch=0, whatsapp_account=SHARED)
        w.add("WhatsApp Account", SHARED, phone_id=PH_SHARED, business_id=WABA_SHARED, token="SHARED-LEGACY-TOKEN", status="Active")
        self.shared_before = dict(w.row("WhatsApp Account", SHARED))
        self.rtl_before = dict(w.row("Sales Agent Settings", RTL))

        from reckon_sales_agent import usage
        self.platform = types.SimpleNamespace(
            get=lambda k, d=None: {"meta_app_id": "999000111222", "meta_app_secret": "x", "meta_verify_token": "x",
                                   "whatsapp_app_status": "Live"}.get(k, d),
            get_password=lambda k, raise_exception=True: {"meta_app_secret": APP_SECRET, "meta_verify_token": VERIFY}.get(k, ""))
        usage.platform_settings = lambda: self.platform
        from reckon_sales_agent.conversations import intake
        self.inboxes = []
        intake.default_inbox = lambda company, channel, ref=None: self.inboxes.append((company, channel, ref)) or "IN-X"
        from reckon_sales_agent.agents import whatsapp_signup as SU
        from reckon_sales_agent.providers.whatsapp_signup import MetaSignup
        self.SU, self.meta = SU, FakeMeta()
        self.client = MetaSignup("999000111222", APP_SECRET, transport=self.meta)

    # helpers
    def connect(self, company, code, ph, waba):
        return self.SU.finish(company, code, waba, ph, client=self.client)

    def connect_a(self):
        return self.connect(CO_A, CODE_A, PH_A, WABA_A)

    def connect_b(self):
        return self.connect(CO_B, CODE_B, PH_B, WABA_B)

    def everything_written(self):
        """Every text the system produced: logs, audit rows, rows of every table except the secret fields themselves."""
        out = [json.dumps(self.logged, default=str), json.dumps(self.w.errors, default=str)]
        out += [json.dumps(r, default=str) for r in self.w.rows("Conv Audit Event")]
        return "\n".join(out)

    def assert_no_secret(self, text, *secrets):
        for secret in secrets:
            self.assertNotIn(secret, text, "a secret value was written where it must never be")


# --------------------------------------------------------------------------- 1. Company isolation: connect and status


class ConnectIsolation(Base):
    def test_a_connects_only_a_and_leaves_b_and_the_shared_account_alone(self):
        account = self.connect_a()
        row = self.w.rows("Sales WhatsApp Connection")[0]
        self.assertEqual((row["company"], row["phone_number_id"], row["waba_id"], row["status"]), (CO_A, PH_A, WABA_A, "Connected"))
        self.assertEqual(self.w.row("Sales Agent Settings", CO_A)["whatsapp_account"], account)
        self.assertNotEqual(self.w.row("Sales Agent Settings", CO_B).get("whatsapp_account"), account)
        self.assertEqual(self.w.row("WhatsApp Account", SHARED), self.shared_before)
        self.assertEqual(self.w.row("Sales Agent Settings", RTL), self.rtl_before)
        self.assertEqual(self.inboxes, [(CO_A, "WhatsApp", account)])

    def test_b_never_sees_a_connection_in_its_status(self):
        self.connect_a()
        mine, theirs = self.SU.status(CO_A), self.SU.status(CO_B)
        self.assertEqual(mine["state"], "connected")
        self.assertEqual(theirs["state"], "not_connected")
        self.assertEqual((theirs["number"], theirs["name"]), ("", ""))

    def test_each_company_gets_its_own_account_token_and_waba(self):
        self.connect_a()
        self.connect_b()
        rows = {r["company"]: r for r in self.w.rows("Sales WhatsApp Connection")}
        self.assertNotEqual(rows[CO_A]["whatsapp_account"], rows[CO_B]["whatsapp_account"])
        self.assertEqual(self.w.row("WhatsApp Account", rows[CO_A]["whatsapp_account"])["token"], TOKEN_A)
        self.assertEqual(self.w.row("WhatsApp Account", rows[CO_B]["whatsapp_account"])["token"], TOKEN_B)
        self.assertEqual(self.SU.connection_for_account(rows[CO_A]["whatsapp_account"]).company, CO_A)
        self.assertEqual(self.SU.connection_for_account(rows[CO_B]["whatsapp_account"]).company, CO_B)

    def test_disconnecting_a_leaves_b_connected_and_keeps_a_conversations(self):
        self.connect_a()
        self.connect_b()
        self.w.add("Sales Conversation", "CV-A", company=CO_A)
        self.assertTrue(self.SU.disconnect(CO_A, client=self.client))
        self.assertEqual(self.SU.status(CO_A)["state"], "disconnected")
        self.assertEqual(self.SU.status(CO_B)["state"], "connected")
        self.assertIn("CV-A", self.w.tables["Sales Conversation"])
        b = [r for r in self.w.rows("Sales WhatsApp Connection") if r["company"] == CO_B][0]
        self.assertEqual(self.w.row("WhatsApp Account", b["whatsapp_account"])["token"], TOKEN_B)

    def test_a_token_check_for_a_only_touches_a(self):
        self.connect_a()
        self.connect_b()
        self.meta.calls.clear()
        self.SU.check(CO_A, client=self.client)
        paths = [c[1] for c in self.meta.calls]
        self.assertTrue(all(p.endswith(PH_A) for p in paths), paths)
        self.assertTrue(all(c[4].get("Authorization") == f"Bearer {TOKEN_A}" for c in self.meta.calls))

    def test_a_connection_that_is_not_connected_routes_nothing(self):
        account = self.connect_a()
        self.SU.disconnect(CO_A, client=self.client)
        self.assertIsNone(self.SU.connection_for_account(account))


# --------------------------------------------------------------------------- 2. a number held by another Company


class NumberHeldElsewhere(Base):
    def assert_refused_quietly(self, company, code, ph, waba, *names):
        calls = len(self.meta.calls)
        with self.assertRaises(self.frappe.ValidationError) as ctx:
            self.connect(company, code, ph, waba)
        message = str(ctx.exception)
        self.assertIn("already connected to another Company", message)
        for name in names:
            self.assertNotIn(name, message)
        self.assertEqual(len(self.meta.calls), calls, "Meta must not be called for a number another Company holds")

    def test_a_number_connected_by_b_is_refused_to_a_without_naming_b(self):
        account_b = self.connect_b()
        self.meta.by_code["code-a-takes-b"] = (TOKEN_A, PH_B, "Acme Shop", "+880 1700-000002")
        self.assert_refused_quietly(CO_A, "code-a-takes-b", PH_B, WABA_B, CO_B, account_b, "Other")
        self.assertEqual([r["company"] for r in self.w.rows("Sales WhatsApp Connection")], [CO_B])
        self.assertEqual(self.w.row("WhatsApp Account", account_b)["token"], TOKEN_B)

    def test_the_shared_reckon_number_is_refused_to_a_customer_company(self):
        self.assert_refused_quietly(CO_A, "code-a-takes-shared", PH_SHARED, WABA_SHARED, RTL, SHARED, "Reckon")
        self.assertEqual(self.w.row("WhatsApp Account", SHARED), self.shared_before)
        self.assertEqual(self.w.rows("Sales WhatsApp Connection"), [])

    def test_a_number_b_disconnected_is_not_taken_by_a_company_that_does_not_own_it(self):
        """Ownership is Meta's call: A's code gives A's token access to A's own number only, so asking for B's number fails
        at Meta and nothing is written for A."""
        account_b = self.connect_b()
        self.SU.disconnect(CO_B, client=self.client)
        self.meta.by_code["code-a-own"] = (TOKEN_A, PH_A, "Acme Shop", "+880 1700-000001")
        with self.assertRaises(self.frappe.ValidationError) as ctx:
            self.connect(CO_A, "code-a-own", PH_B, WABA_B)
        self.assertNotIn(CO_B, str(ctx.exception))
        self.assertEqual([r["company"] for r in self.w.rows("Sales WhatsApp Connection")], [CO_B])
        self.assertNotEqual(self.w.row("Sales Agent Settings", CO_A).get("whatsapp_account"), account_b)
        self.assertEqual(self.w.row("Sales WhatsApp Connection", self.w.rows("Sales WhatsApp Connection")[0]["name"])["company"], CO_B)

    def test_DEFECT_ES4_5_a_number_b_released_can_move_to_the_company_that_really_owns_it(self):
        """ES4-5 (CA3): ``refusal`` and a code comment say a number another Company disconnected can be taken over, but
        ``finish`` still refuses it with "already connected to another Company" because the old Company's Sales Agent
        Settings keep ``whatsapp_account`` after a disconnect. Either clear it on disconnect or drop the takeover promise.
        (Safety is fine either way: nothing of B's is touched.)"""
        self.connect_b()
        self.SU.disconnect(CO_B, client=self.client)
        self.meta.by_code["code-a-owns-b-number"] = (TOKEN_A, PH_B, "Acme Shop", "+880 1700-000002")
        self.connect(CO_A, "code-a-owns-b-number", PH_B, WABA_B)
        self.assertEqual(self.SU.status(CO_A)["state"], "connected")
        self.assertIsNone(self.w.row("Sales Agent Settings", CO_B).get("whatsapp_account") and
                          self.w.row("Sales Agent Settings", CO_A).get("whatsapp_account") ==
                          self.w.row("Sales Agent Settings", CO_B).get("whatsapp_account") or None,
                          "both Companies would now claim one account and its messages would be dropped")

    def test_the_same_company_may_reconnect_its_own_number_and_keeps_its_pin(self):
        account = self.connect_a()
        first_pin = self.meta.registered_pins()[-1]
        self.assertEqual(self.connect_a(), account)
        self.assertEqual(len(self.w.rows("Sales WhatsApp Connection")), 1)
        self.assertEqual(self.meta.registered_pins()[-1], first_pin, "a reconnect must reuse the stored PIN (10 per 72 hours)")
        self.SU.disconnect(CO_A, client=self.client)
        self.assertEqual(self.connect_a(), account)
        self.assertEqual(self.SU.status(CO_A)["state"], "connected")

    def test_bad_ids_and_codes_are_refused_before_any_call_to_meta(self):
        for code, waba, phone in (("", WABA_A, PH_A), ("short", WABA_A, PH_A), (CODE_A, "abc", PH_A), (CODE_A, WABA_A, ""),
                                  (CODE_A, WABA_A, "1 OR 1=1"), (CODE_A, "../" + WABA_A, PH_A), ("bad code!", WABA_A, PH_A)):
            with self.assertRaises(self.frappe.ValidationError, msg=(code, waba, phone)):
                self.SU.finish(CO_A, code, waba, phone, client=self.client)
        self.assertEqual(self.meta.calls, [])
        self.assertEqual(self.w.rows("Sales WhatsApp Connection"), [])


# --------------------------------------------------------------------------- 3. secrets never leave


class NoSecretsLeak(Base):
    def full_cycle(self):
        self.connect_a()
        self.SU.check(CO_A, client=self.client)
        status = self.SU.status(CO_A)
        self.meta.token_ok = False
        self.SU.check(CO_A, client=self.client)
        expired = self.SU.status(CO_A)
        self.meta.token_ok = True
        self.SU.disconnect(CO_A, client=self.client)
        return status, expired, self.SU.status(CO_A)

    def test_token_pin_and_secrets_are_in_no_log_audit_row_or_status(self):
        outputs = self.full_cycle()
        pin = self.meta.registered_pins()[0]
        self.assertRegex(pin, r"^\d{6}$")
        everything = self.everything_written() + json.dumps(outputs, default=str)
        self.assert_no_secret(everything, TOKEN_A, pin, APP_SECRET, VERIFY, CODE_A)
        events = [r["event"] for r in self.w.rows("Conv Audit Event")]
        self.assertIn("whatsapp_connected", events)
        self.assertIn("whatsapp_token_expired", events)
        self.assertIn("whatsapp_disconnected", events)

    def test_audit_rows_hold_only_ids(self):
        self.full_cycle()
        for row in self.w.rows("Conv Audit Event"):
            detail = json.loads(row["detail_json"])
            self.assertTrue(set(detail) <= {"phone_number_id", "waba_id", "kind", "code"}, detail)
            for value in detail.values():
                self.assertRegex(str(value), r"^[0-9A-Za-z_]{0,30}$")

    def test_the_token_goes_only_in_the_authorization_header_never_in_an_address_or_body(self):
        self.full_cycle()
        for _method, url, params, body, headers in self.meta.calls:
            self.assertNotIn(TOKEN_A, url)
            self.assertNotIn(TOKEN_A, json.dumps(params))
            self.assertNotIn(TOKEN_A, json.dumps(body))
            self.assertTrue(url.startswith("https://graph.facebook.com/"), url)
            if "oauth/access_token" not in url:
                self.assertEqual(headers.get("Authorization"), f"Bearer {TOKEN_A}")
        # the app secret is sent once, in the code exchange, and nowhere else
        carriers = [c for c in self.meta.calls if APP_SECRET in json.dumps(c[2]) + json.dumps(c[3]) + c[1]]
        self.assertEqual([c[1].rsplit("/", 1)[-1] for c in carriers], ["access_token"])

    def test_a_meta_error_is_never_passed_on_word_for_word(self):
        # the fake's error text holds a token; the customer sees a plain sentence and the audit row only a kind and a code
        with self.assertRaises(self.frappe.ValidationError) as ctx:
            self.SU.finish(CO_A, "unknown-code-123", WABA_A, PH_A, client=self.client)
        self.assert_no_secret(str(ctx.exception) + self.everything_written(), TOKEN_A, "bad code")
        row = self.w.rows("Conv Audit Event")[-1]
        self.assertEqual(row["event"], "whatsapp_connect_failed")
        self.assertEqual(set(json.loads(row["detail_json"])), {"kind", "code"})

    def test_a_failed_register_leaves_no_connection_and_no_token_behind(self):
        self.meta.fail["/register"] = (400, {"error": {"code": 133016, "message": f"Bearer {TOKEN_A} rate"}})
        with self.assertRaises(self.frappe.ValidationError) as ctx:
            self.connect_a()
        self.assert_no_secret(str(ctx.exception) + self.everything_written(), TOKEN_A)
        self.assertEqual(self.w.rows("Sales WhatsApp Connection"), [])
        self.assertEqual([r for r in self.w.rows("WhatsApp Account") if r["name"] != SHARED], [])
        self.assertEqual(self.w.row("Sales Agent Settings", CO_A).get("whatsapp_account"), None)

    def test_an_expired_token_is_marked_and_says_nothing_secret(self):
        self.connect_a()
        self.meta.token_ok = False
        out = self.SU.check(CO_A, client=self.client)
        self.assertEqual(out["state"], "token_expired")
        self.assert_no_secret(json.dumps(out) + self.everything_written(), TOKEN_A)

    def test_disconnect_deletes_our_copy_of_the_token_and_pin_even_when_meta_refuses(self):
        account = self.connect_a()
        self.meta.fail["subscribed_apps"] = (400, {"error": {"code": 190, "message": "expired"}})
        self.assertTrue(self.SU.disconnect(CO_A, client=self.client))
        row = self.w.rows("Sales WhatsApp Connection")[0]
        self.assertEqual((row["status"], row.get("access_token"), row.get("register_pin")), ("Disconnected", "", ""))
        self.assertEqual(self.w.row("WhatsApp Account", account)["token"], "")
        self.assertFalse(self.SU.disconnect(CO_A, client=self.client), "a second disconnect has nothing to do")

    def test_nothing_secret_in_a_repr_or_in_the_status_answer(self):
        from reckon_sales_agent.providers.whatsapp_signup import TokenGrant
        account = self.connect_a()
        conn = self.SU.connection_for_account(account)
        self.assertEqual(conn.token, TOKEN_A)
        self.assert_no_secret(repr(conn) + repr(TokenGrant(TOKEN_A, 100)) + str(conn), TOKEN_A)
        self.assertEqual(set(self.SU.status(CO_A)), {"state", "tone", "text", "can_connect", "can_disconnect", "number", "name",
                                                     "connected_on", "problem", "numbers", "can_add"})
        self.assert_no_secret(json.dumps(self.SU.status(CO_A), default=str), TOKEN_A)

    def test_the_provider_adapter_has_no_logging_and_the_agent_never_formats_a_token_into_text(self):
        provider = read("providers", "whatsapp_signup.py")
        for needle in ("log_error", "print(", "logging", "logger", "traceback"):
            self.assertNotIn(needle, provider, needle)
        agent = read("agents", "whatsapp_signup.py")
        for line in agent.splitlines():
            if "frappe.throw" in line or "log_error" in line or "print(" in line:
                self.assertNotRegex(line, r"token|pin|secret", line)

    def test_the_stored_secret_fields_are_password_fields_nobody_can_read_through_a_list(self):
        schema = json.loads(read("reckon_sales_agent", "doctype", "sales_whatsapp_connection", "sales_whatsapp_connection.json"))
        fields = {f["fieldname"]: f for f in schema["fields"]}
        for name in ("access_token", "register_pin"):
            self.assertEqual(fields[name]["fieldtype"], "Password", name)
            self.assertTrue(fields[name].get("hidden") and fields[name].get("no_copy"), name)
        self.assertEqual(fields["phone_number_id"]["unique"], 1, "the database must refuse one number on two Companies")
        roles = {p["role"]: p for p in schema["permissions"]}
        self.assertNotIn("write", roles.get("Reckon Sales Agent Manager", {}), "a Company manager must not edit the connection row")
        self.assertFalse(read_fields(self.SU._row))


    def test_one_connection_per_company_is_decided_in_code_because_company_is_not_unique(self):
        """CA3 chose code over a unique index on ``company`` (a Company may hold a released row and a live one). The pick must
        always prefer the live row, so status and disconnect never act on a stale one."""
        pick = self.SU.pick_row
        newest_first = [{"name": "new-off", "status": "Disconnected"}, {"name": "old-exp", "status": "Token expired"},
                        {"name": "older-on", "status": "Connected"}]
        self.assertEqual(pick(newest_first)["name"], "older-on")
        self.assertEqual(pick(newest_first[:2])["name"], "old-exp")
        self.assertEqual(pick([newest_first[0]])["name"], "new-off")
        self.assertIsNone(pick([]))


def read_fields(row_fn):
    """The fields ``_row`` reads must never include a secret."""
    import inspect
    source = inspect.getsource(row_fn)
    return re.findall(r'"(access_token|register_pin)"', source)


# --------------------------------------------------------------------------- 4. webhook routing (ES2)


class WebhookRouting(Base):
    def setUp(self):
        super().setUp()
        self.acc_a, self.acc_b = self.connect_a(), self.connect_b()
        from reckon_sales_agent.conversations import wa_routing
        self.R = wa_routing

    def payload(self, *pairs, body=BODY):
        return {"object": "whatsapp_business_account", "entry": [
            {"id": waba, "changes": [{"field": "messages", "value": {
                "metadata": {"phone_number_id": phone, "display_phone_number": "8801700000000"},
                "messages": [{"from": "88017", "text": {"body": body}}]}}]} for waba, phone in pairs]}

    def doc(self, account, **kw):
        values = {"whatsapp_account": account, "type": "Incoming", **kw}
        return types.SimpleNamespace(get=lambda k, d=None: values.get(k, d))

    def test_each_number_goes_to_its_own_company(self):
        routed, dropped = self.R.route_payload(self.payload((WABA_A, PH_A), (WABA_B, PH_B)))
        self.assertEqual(sorted(c for _t, c in routed), [CO_A, CO_B])
        self.assertEqual(dropped, 0)

    def test_the_shared_account_still_goes_to_reckon(self):
        routed, _ = self.R.route_payload(self.payload((WABA_SHARED, PH_SHARED)))
        self.assertEqual([c for _t, c in routed], [RTL])

    def test_a_waba_id_that_does_not_belong_to_the_number_is_dropped(self):
        routed, dropped = self.R.route_payload(self.payload((WABA_B, PH_A)))   # A's number claimed under B's WABA
        self.assertEqual((routed, dropped), ([], 1))

    def test_unknown_ids_are_dropped_and_the_log_has_no_body_name_or_full_id(self):
        routed, dropped = self.R.route_payload(self.payload(("999999999999999", "888888888888888")))
        self.assertEqual((routed, dropped), ([], 1))
        text = json.dumps(self.logged)
        self.assertIn("unknown_account", text)
        self.assertNotIn(BODY, text)
        self.assertNotIn("888888888888888", text)
        self.assertNotIn("8801700000000", text)

    def test_a_number_two_accounts_claim_is_dropped_not_guessed(self):
        self.w.add("WhatsApp Account", "DUP", phone_id=PH_A, business_id=WABA_A)
        self.assertEqual(self.R.route_payload(self.payload((WABA_A, PH_A))), ([], 1))

    def test_an_account_two_companies_use_is_dropped(self):
        self.w.row("Sales Agent Settings", CO_B)["whatsapp_account"] = self.acc_a
        self.assertIsNone(self.R.company_for_account(self.acc_a))

    def test_the_company_is_never_read_from_the_payload(self):
        evil = self.payload((WABA_A, PH_A))
        evil["entry"][0]["company"] = CO_B
        evil["entry"][0]["changes"][0]["value"]["company"] = CO_B
        evil["entry"][0]["changes"][0]["value"]["metadata"]["company"] = CO_B
        routed, _ = self.R.route_payload(evil)
        self.assertEqual([c for _t, c in routed], [CO_A])

    def test_a_record_whose_account_the_post_did_not_name_is_dropped(self):
        self.frappe.local.rsa_wa_targets = self.R.extract_targets(self.payload((WABA_B, PH_B)))
        self.assertIsNone(self.R.company_for_doc(self.doc(self.acc_a)))
        self.assertIn("account_mismatch", json.dumps(self.logged))
        self.assertNotIn(BODY, json.dumps(self.logged))

    def test_a_record_with_no_known_post_follows_its_own_account_only(self):
        self.frappe.local.rsa_wa_targets = []
        self.assertEqual(self.R.company_for_doc(self.doc(self.acc_b)), CO_B)
        self.assertIsNone(self.R.company_for_doc(self.doc("NO-SUCH-ACCOUNT")))
        self.assertIsNone(self.R.company_for_doc(self.doc(None)))

    def test_a_disconnected_company_keeps_its_account_but_the_number_never_reaches_another(self):
        self.SU.disconnect(CO_A, client=self.client)
        routed, dropped = self.R.route_payload(self.payload((WABA_A, PH_A)))
        company = [c for _t, c in routed]
        self.assertIn(company, ([], [CO_A]), "a disconnected number may be dropped or stay with its own Company, never elsewhere")
        self.assertNotIn(CO_B, company)

    def test_a_flood_of_targets_is_capped(self):
        pairs = [(f"2{n:014d}", f"1{n:014d}") for n in range(500)]
        self.assertLessEqual(len(self.R.extract_targets(self.payload(*pairs))), self.R.MAX_TARGETS)

    def test_odd_input_never_raises(self):
        for bad in (None, "x", 5, [], {"entry": None}, {"entry": [None, 3, "x", {"id": {}, "changes": [None]}]},
                    {"entry": [{"id": "../../etc", "changes": [{"field": "messages", "value": "x"}]}]}):
            self.assertEqual(self.R.route_payload(bad), ([], 0))


# --------------------------------------------------------------------------- 5. webhook signature


class Signature(Base):
    def request(self, body=b'{"entry":[]}', header=None, method="POST", path=None):
        from reckon_sales_agent.conversations.channels import whatsapp as W
        headers = {W.SIGNATURE_HEADER: header} if header is not None else {}
        self.frappe.local.request = types.SimpleNamespace(
            method=method, path=path or W.WEBHOOK_PATH, get_data=lambda: body, headers=types.SimpleNamespace(
                get=lambda k, d=None: headers.get(k, d)))
        return W.enforce_webhook_signature

    def test_missing_wrong_and_forged_signatures_are_refused(self):
        body = b'{"entry":[{"id":"1"}]}'
        for header in (None, "", "sha256=", "sha256=00", "md5=abc", signed(body, "another secret"), signed(b"other body"),
                       signed(body).upper(), "sha256=" + signed(body)[7:] + "0", f" {signed(body)}"):
            check = self.request(body, header)
            with self.assertRaises(self.frappe.AuthenticationError, msg=header):
                check()

    def test_a_correct_signature_on_the_raw_bytes_passes(self):
        body = b'{ "entry" : [ {"id":"1"} ] }  '       # odd spacing: only the raw bytes match
        self.request(body, signed(body))()
        reserialised = json.dumps(json.loads(body)).encode()
        with self.assertRaises(self.frappe.AuthenticationError):
            self.request(body, signed(reserialised))()

    def test_other_requests_are_left_alone(self):
        for method, path in (("GET", None), ("POST", "/api/method/something.else"), ("PUT", None)):
            self.request(b"x", None, method, path)()
        self.frappe.local.request = None
        self.R = None
        from reckon_sales_agent.conversations.channels import whatsapp as W
        W.enforce_webhook_signature()

    def test_with_no_secret_stored_it_warns_without_the_body_and_lets_the_post_through(self):
        self.platform.get = lambda k, d=None: None
        self.request(BODY.encode(), None)()
        self.assertEqual(self.logged[-1][0], "WhatsApp webhook not verified")
        self.assert_no_secret(json.dumps(self.logged), BODY, APP_SECRET)

    def test_a_refusal_logs_no_body_no_secret_no_signature(self):
        header = "sha256=" + "ab" * 32
        with self.assertRaises(self.frappe.AuthenticationError):
            self.request(BODY.encode(), header)()
        self.assertEqual(self.logged[-1][0], "WhatsApp webhook rejected")
        self.assert_no_secret(json.dumps(self.logged), BODY, APP_SECRET, header)

    @unittest.expectedFailure
    def test_DEFECT_ES4_2_the_signature_check_and_the_id_note_are_wired_in_hooks(self):
        """ES4-2 (lead-owned hooks.py): ``enforce_webhook_signature`` and ``note_webhook_targets`` are not in ``before_request``,
        so no WhatsApp webhook signature is checked and ES2's cross-check of ids never runs. Remove expectedFailure when wired."""
        hooks = read("hooks.py")
        self.assertIn("enforce_webhook_signature", hooks)
        self.assertIn("note_webhook_targets", hooks)
        self.assertLess(hooks.index("enforce_webhook_signature"), hooks.index("note_webhook_targets"),
                        "the signature must be checked before the ids are noted")
        self.assertIn("before_request", hooks)


# --------------------------------------------------------------------------- 6. manager only, Company from the session


class ApiSurface(unittest.TestCase):
    """The endpoints cannot be imported under the in-memory frappe, so these read the source (the same way the other
    API guards do). The behaviour behind them is tested above."""

    ENDPOINTS = ("whatsapp_signup_setup", "whatsapp_signup_finish", "whatsapp_connection", "whatsapp_disconnect", "whatsapp_check")

    def body(self, name):
        source = read("api_channels.py")
        start = source.index(f"def {name}(")
        decorators = source[:start].rsplit("\n\n\n", 1)[-1]
        rest = source[start:].split("\n\n\n", 1)[0]
        return decorators, rest

    def test_every_endpoint_asks_for_a_manager_before_doing_anything(self):
        for name in self.ENDPOINTS:
            _dec, body = self.body(name)
            lines = [line.strip() for line in body.splitlines()[1:] if line.strip() and not line.strip().startswith(('"""', '#'))]
            code = [ln for ln in lines if not ln.startswith(("from ", "import ")) and '"""' not in ln]
            self.assertEqual(code[0], "_require_manager()", f"{name}: the first statement must be the manager check")

    def test_the_company_comes_from_the_session_never_from_the_request(self):
        for name in self.ENDPOINTS:
            _dec, body = self.body(name)
            signature = body.split("\n", 1)[0]
            self.assertNotRegex(signature, r"\bcompany\b", f"{name} must not take a company argument")
            self.assertNotIn("form_dict", body, name)
            self.assertNotIn("frappe.request", body, name)
            if name != "whatsapp_signup_setup":
                self.assertIn("current_company()", body, name)

    def test_connect_disconnect_and_check_are_post_only_and_rate_limited(self):
        for name in ("whatsapp_signup_finish", "whatsapp_disconnect", "whatsapp_check"):
            decorators, _body = self.body(name)
            self.assertIn('methods=["POST"]', decorators, name)
            self.assertIn("rate_limit(", decorators, name)
        for name in ENDPOINTS_GET:
            self.assertNotIn("allow_guest", self.body(name)[0])

    def test_no_endpoint_is_open_to_guests(self):
        for name in self.ENDPOINTS:
            self.assertNotIn("allow_guest", self.body(name)[0], name)

    def test_the_setup_answer_carries_no_secret(self):
        _dec, body = self.body("whatsapp_signup_setup")
        self.assertNotIn("secret", body)
        self.assertNotIn("verify_token", body)
        self.assertNotIn("get_password", body)
        self.assertEqual(set(re.findall(r'"(\w+)":', body.split("return", 1)[1])), {"app_id", "config_id", "version", "extras"})  # extras: the FB.login options, not a secret

    def test_the_manager_role_check_is_admin_or_an_approver_role(self):
        studio = read("api_studio.py")
        self.assertIn('frappe.session.user == "Administrator" or bool(set(frappe.get_roles()) & APPROVER_ROLES)', studio)
        from reckon_sales_agent import constants
        self.assertEqual(set(constants.APPROVER_ROLES), {constants.ADMIN_ROLE, constants.MANAGER_ROLE, *constants.VENDOR_ROLES})
        self.assertNotIn("Reckon Sales Agent User", constants.APPROVER_ROLES)


ENDPOINTS_GET = ("whatsapp_signup_setup", "whatsapp_connection")


# --------------------------------------------------------------------------- 7. sending and templates per Company (ES3)


class SendingPerCompany(Base):
    """Replies must leave from the Company's own account. A Company with no account of its own must never fall back to the
    provider app's default account (that is the shared Reckon number)."""

    def message(self, company, text="hello"):
        m = types.SimpleNamespace(name="M1", company=company, recipient="+8801700000999", body=text,
                                  whatsapp_template=None, whatsapp_params=None)
        m.get = lambda k, d=None: getattr(m, k, d)
        return m

    def settings(self):
        from reckon_sales_agent import usage
        return usage.get_settings

    def test_a_reply_uses_the_senders_own_account(self):
        from reckon_sales_agent.providers import channels
        account_a, account_b = self.connect_a(), self.connect_b()
        channels._whatsapp(self.message(CO_A), self.settings()(CO_A))
        channels._whatsapp(self.message(CO_B), self.settings()(CO_B))
        sent = [r for r in self.w.rows("WhatsApp Message") if r.get("type") == "Outgoing"]
        self.assertEqual([r["whatsapp_account"] for r in sent], [account_a, account_b])

    def test_DEFECT_ES4_3_a_company_with_no_account_of_its_own_does_not_send_through_the_default_account(self):
        # ES4-3 (CA1 ES3, providers/channels._whatsapp): with no ``whatsapp_account`` on the Company, no account is put on the
        # Outgoing record and frappe_whatsapp uses its default one, the shared Reckon number. Must raise ChannelUnavailable.
        from reckon_sales_agent.providers import channels
        with self.assertRaises(Exception) as ctx:
            channels._whatsapp(self.message(CO_B), self.settings()(CO_B))
        self.assertIsInstance(ctx.exception, channels.ChannelUnavailable,
                              "an Outgoing WhatsApp Message with no account would go out from the shared default number")
        self.assertEqual([r for r in self.w.rows("WhatsApp Message") if r.get("type") == "Outgoing"], [])

    def test_DEFECT_ES4_4_a_disconnected_company_does_not_send(self):
        # ES4-4 (CA1 ES3): disconnect sets whatsapp_enabled 0 and blanks the token but keeps the account name; the send path
        # does not look at either, so it still tries (Meta refuses). It should refuse in plain words before calling the provider.
        from reckon_sales_agent.providers import channels
        self.connect_a()
        self.SU.disconnect(CO_A, client=self.client)
        with self.assertRaises(channels.ChannelUnavailable):
            channels._whatsapp(self.message(CO_A), self.settings()(CO_A))
        self.assertEqual([r for r in self.w.rows("WhatsApp Message") if r.get("type") == "Outgoing"], [])



class CloudSendAndTemplates(Base):
    """ES3 (conversations/wa_connection.py): a connected Company sends and reads templates with its OWN token, number and
    WABA; one that has a connection that is not live never falls back to the shared number."""

    def setUp(self):
        super().setUp()
        self.frappe.db.table_exists = lambda name: True
        self.acc_a, self.acc_b = self.connect_a(), self.connect_b()
        from reckon_sales_agent.conversations import wa_connection
        from reckon_sales_agent.providers.whatsapp_cloud import WhatsAppCloud
        self.WC, self.calls, self.reply = wa_connection, [], {}
        self.cloud = WhatsAppCloud(transport=self.transport)

    def transport(self, method, url, options):
        self.calls.append((method, url, dict(options.get("params") or {}), dict(options.get("json") or {}),
                           dict(options.get("headers") or {})))
        for fragment, answer in self.reply.items():
            if fragment in url:
                return answer
        if url.endswith("/messages"):
            return 200, {"messages": [{"id": "wamid.FAKE1"}]}
        return 200, {"data": [{"name": "hello", "status": "APPROVED", "category": "UTILITY", "language": "en",
                               "components": [{"type": "BODY", "text": "Hi {{1}}"}]}]}

    def test_each_company_sends_with_its_own_token_and_number(self):
        self.WC.send(CO_A, "+8801700000999", "hi", None, client=self.cloud)
        self.WC.send(CO_B, "+8801700000999", "hi", None, client=self.cloud)
        (_m, url_a, _p, _j, head_a), (_m2, url_b, _p2, _j2, head_b) = self.calls
        self.assertTrue(url_a.endswith(f"/{PH_A}/messages") and head_a["Authorization"] == f"Bearer {TOKEN_A}")
        self.assertTrue(url_b.endswith(f"/{PH_B}/messages") and head_b["Authorization"] == f"Bearer {TOKEN_B}")

    def test_a_token_never_travels_in_an_address_body_or_params(self):
        self.WC.send(CO_A, "+8801700000999", "hi", None, client=self.cloud)
        self.WC.refresh_templates(CO_A, client=self.cloud)
        for _m, url, params, body, _h in self.calls:
            self.assertNotIn(TOKEN_A, url + json.dumps(params) + json.dumps(body))

    def test_an_expired_token_is_marked_once_never_retried_and_leaks_nothing(self):
        from reckon_sales_agent.conversations.errors import ChannelError
        self.reply["/messages"] = (400, {"error": {"code": 190, "message": f"Bearer {TOKEN_A} expired"}})
        for _ in range(2):
            with self.assertRaises(ChannelError) as ctx:
                self.WC.send(CO_A, "+8801700000999", "hi", None, client=self.cloud)
            self.assert_no_secret(str(ctx.exception), TOKEN_A)
        sends = [c for c in self.calls if c[1].endswith("/messages")]
        self.assertEqual(len(sends), 1, "after 190 there must be no second call with the dead token")
        self.assertEqual(self.SU.status(CO_A)["state"], "token_expired")
        self.assertEqual(self.SU.status(CO_B)["state"], "connected", "B's connection is untouched by A's expiry")
        self.assert_no_secret(self.everything_written(), TOKEN_A)
        self.assertEqual([r["event"] for r in self.w.rows("Conv Audit Event")].count("whatsapp_token_expired"), 1)

    def test_a_company_whose_connection_is_not_live_never_falls_back_to_the_shared_number(self):
        from reckon_sales_agent.conversations.channels import whatsapp as W
        from reckon_sales_agent.conversations.errors import ChannelError
        shared = []
        self.addCleanup(setattr, W, "shared_send", W.shared_send)
        W.shared_send = lambda *a, **k: shared.append(a) or "shared-id"
        for kind in ("expire", "disconnect"):
            if kind == "expire":
                self.WC.mark_expired(CO_A)
            else:
                self.SU.disconnect(CO_A, client=self.client)
            with self.assertRaises(ChannelError, msg=kind):
                W.default_send(CO_A, "+8801700000999", "hi", None)
        self.assertEqual(shared, [])
        self.assertEqual([c for c in self.calls if c[1].endswith("/messages")], [])

    def test_a_connection_row_that_points_at_another_companys_account_is_not_used(self):
        row = [r for r in self.w.rows("Sales WhatsApp Connection") if r["company"] == CO_B][0]
        row["whatsapp_account"] = self.acc_a          # a corrupted or forged row: B names A's account
        route = self.WC.route_for(CO_B)
        self.assertNotEqual(route.token, TOKEN_A)
        self.assertNotIn(TOKEN_A, repr(route))
        self.assertEqual(route.kind, "Token expired")
        from reckon_sales_agent.conversations.errors import ChannelError
        with self.assertRaises(ChannelError):
            self.WC.send(CO_B, "+8801700000999", "hi", None, client=self.cloud)
        self.assertEqual(self.calls, [])

    def test_templates_are_read_from_the_companys_own_waba_and_cached_apart(self):
        self.WC.refresh_templates(CO_A, client=self.cloud)
        self.WC.refresh_templates(CO_B, client=self.cloud)
        (_m, url_a, _p, _j, head_a), (_m2, url_b, _p2, _j2, head_b) = self.calls
        self.assertIn(f"/{WABA_A}/message_templates", url_a)
        self.assertEqual(head_a["Authorization"], f"Bearer {TOKEN_A}")
        self.assertIn(f"/{WABA_B}/message_templates", url_b)
        self.assertEqual(head_b["Authorization"], f"Bearer {TOKEN_B}")
        self.assertNotEqual(self.WC.TEMPLATE_CACHE + CO_A, self.WC.TEMPLATE_CACHE + CO_B)

    def test_a_template_event_for_a_waba_refreshes_only_its_company_and_an_unknown_waba_is_dropped_quietly(self):
        self.WC.refresh_templates(CO_A, client=self.cloud)
        self.WC.refresh_templates(CO_B, client=self.cloud)
        event = {"entry": [{"id": WABA_A, "changes": [{"field": "message_template_status_update",
                                                       "value": {"message_template_name": "hello", "event": "PAUSED",
                                                                 "reason": BODY}}]}]}
        self.assertEqual(self.WC.on_template_event(event), 1)
        self.assertFalse(self.w.cache.get(self.WC.TEMPLATE_CACHE + CO_A))
        self.assertTrue(self.w.cache.get(self.WC.TEMPLATE_CACHE + CO_B), "B's cached templates must stay")
        event["entry"][0]["id"] = "999999999999999"
        self.assertEqual(self.WC.on_template_event(event), 0)
        self.assert_no_secret(json.dumps(self.logged), BODY, "999999999999999")

    def test_a_template_event_for_a_waba_two_rows_claim_is_dropped(self):
        self.w.add("Sales WhatsApp Connection", "DUPCONN", company=CO_B, waba_id=WABA_A, phone_number_id="100000000000099",
                   status="Connected")
        event = {"entry": [{"id": WABA_A, "changes": [{"field": "message_template_status_update", "value": {}}]}]}
        self.assertEqual(self.WC.on_template_event(event), 0)

    def test_the_company_never_comes_from_an_argument_of_the_template_event(self):
        event = {"entry": [{"id": WABA_A, "company": CO_B,
                            "changes": [{"field": "message_template_status_update", "value": {"company": CO_B}}]}]}
        self.WC.refresh_templates(CO_A, client=self.cloud)
        self.WC.refresh_templates(CO_B, client=self.cloud)
        self.WC.on_template_event(event)
        self.assertFalse(self.w.cache.get(self.WC.TEMPLATE_CACHE + CO_A))
        self.assertTrue(self.w.cache.get(self.WC.TEMPLATE_CACHE + CO_B))

    def test_DEFECT_ES4_3b_a_company_with_no_connection_and_no_account_does_not_send_through_the_shared_number(self):
        # ES4-3 again through ``default_send``: with no connection of its own, a Company's message takes the shared provider
        # path (by design "exactly as before"), and with no ``whatsapp_account`` in its settings that path sends from the
        # provider app's default account, the shared Reckon number. A Company that never connected should be refused.
        from reckon_sales_agent.conversations.channels import whatsapp as W
        self.w.add("Company", "Never Connected Ltd")
        self.w.add("Sales Agent Settings", "Never Connected Ltd", company="Never Connected Ltd", kill_switch=0)
        from reckon_sales_agent.conversations.errors import ChannelError
        with self.assertRaises(ChannelError):
            W.default_send("Never Connected Ltd", "+8801700000999", "hi", None)
        out = [r for r in self.w.rows("WhatsApp Message") if r.get("type") == "Outgoing"]
        self.assertEqual(out, [], "a message left for the shared Reckon number on behalf of a Company that never connected")

if __name__ == "__main__":
    unittest.main()
