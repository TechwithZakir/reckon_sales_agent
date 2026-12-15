"""LC1: the real whitelisted functions of ``api_v1_leadcapture`` on the in-memory site: bearer-only authentication that ignores
session cookies, the JSON envelope, status codes and headers, body limits, secrets in logs, and the Desk token functions."""
import json
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from lc_support import A, B, LCWorld  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.w = LCWorld().standard_site()
        self.w.install()
        self.addCleanup(self.w.uninstall)
        self.w.wire()
        self.token, self.tid = self.w.issue()
        self.w.bearer(self.token)

    def ok(self, fn, method="GET", body=None, query=None, **headers):
        status, out, _h = self.w.call(fn, method, body, query, **headers)
        self.assertEqual((status, out.get("ok")), (200, True), out)
        return out["data"]

    def refused(self, fn, status, code, method="GET", body=None, query=None, **headers):
        got, out, h = self.w.call(fn, method, body, query, **headers)
        self.assertEqual((got, out.get("ok"), out.get("code")), (status, False, code), out)
        return out, h


class CookieTests(Base):
    """A browser session must change nothing: only the bearer token decides who is calling and for which Company."""

    def test_a_logged_in_users_cookie_without_a_token_is_not_accepted(self):
        self.w.user = "boss@a.com"           # a real Desk session in this browser
        self.w.headers.pop("X-Reckon-Token")
        for fn, method in (("me", "GET"), ("lookup", "GET"), ("lists", "GET"), ("resolve", "POST"), ("capture", "POST")):
            self.refused(fn, 401, "invalid_token", method, {"business_name": "X Shop"}, {"domain": "x.com"},
                         Idempotency_Key="idem-key-0001")
        self.assertEqual(self.w.prospects(), [])

    def test_the_token_is_read_from_its_own_header_not_authorization(self):
        # Frappe rejects any two-part Authorization header before our code runs, so that header must not be the carrier.
        self.w.headers["Authorization"] = "Bearer " + self.w.headers.pop("X-Reckon-Token")
        self.refused("me", 401, "invalid_token")

    def test_the_token_decides_the_company_not_the_cookie(self):
        self.w.user = "bob@b.com"            # the browser is logged in as a user of the OTHER Company
        data = self.ok("me")
        self.assertEqual((data["company"], data["user"]), (A, "rahim@a.com"))
        out = self.ok("capture", "POST", {"business_name": "Cookie Test Shop"}, Idempotency_Key="idem-key-0001")
        self.assertEqual(self.w.row("Sales Prospect", out["prospect"])["company"], A)
        self.assertEqual(self.w.row("Sales Prospect", out["prospect"])["captured_by"], "rahim@a.com")
        self.assertEqual(self.w.user, "bob@b.com")   # the session is put back afterwards
        self.assertTrue(all(a[3] == "rahim@a.com" for a in self.w.activity))  # the audit names the token's user

    def test_a_guest_session_works_with_a_token(self):
        self.w.user = "Guest"
        self.assertEqual(self.ok("me")["company"], A)

    def test_a_managers_cookie_does_not_widen_a_users_token(self):
        self.w.user = "boss@a.com"
        self.assertEqual(self.ok("me")["user"], "rahim@a.com")

    def test_company_in_the_query_or_body_changes_nothing(self):
        self.assertEqual(self.ok("lookup", query={"domain": "x.com", "company": B})["matches"], [])
        out = self.ok("capture", "POST", {"business_name": "Sneaky", "company": B}, Idempotency_Key="idem-key-0002")
        self.assertEqual(self.w.row("Sales Prospect", out["prospect"])["company"], A)


class EnvelopeTests(Base):
    def test_success_and_error_shapes_and_security_headers(self):
        status, out, headers = self.w.call("me")
        self.assertEqual((status, out["ok"]), (200, True))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.w.headers["X-Reckon-Token"] = "nope"
        status, out, headers = self.w.call("me")
        self.assertEqual((status, out["ok"], out["code"]), (401, False, "invalid_token"))
        self.assertIsInstance(out["error"], str)
        self.assertNotIn("retry_after", out)

    def test_wrong_method_is_405(self):
        self.refused("capture", 405, "bad_method", "GET")
        self.refused("me", 405, "bad_method", "POST")
        self.refused("resolve", 405, "bad_method", "GET")

    def test_429_carries_retry_after_in_header_and_body(self):
        self.w.frappe.conf["leadcapture_limits"] = {"token": {"capture": [1, 50]}}
        self.ok("capture", "POST", {"business_name": "One Shop"}, Idempotency_Key="idem-key-0001")
        out, headers = self.refused("capture", 429, "rate_limited", "POST", {"business_name": "Two Shop"}, Idempotency_Key="idem-key-0002")
        self.assertGreater(out["retry_after"], 0)
        self.assertEqual(headers["Retry-After"], str(out["retry_after"]))

    def test_burst_revokes_then_everything_is_401(self):
        got = None
        for i in range(30):
            status, out, _h = self.w.call("capture", "POST", {"business_name": f"Burst Shop {i}"}, Idempotency_Key=f"burst-key-{i:04d}")
            if status == 429 and out["code"] == "token_revoked_burst":
                got = out
                break
        self.assertIsNotNone(got)
        self.refused("me", 401, "invalid_token")

    def test_quota_exceeded_is_403(self):
        self.w.limit[A] = 0
        self.refused("capture", 403, "quota_exceeded", "POST", {"business_name": "Late Shop"}, Idempotency_Key="idem-key-0003")

    def test_feature_off_is_403(self):
        self.w.row("Sales Agent Settings", A)["leadcapture_enabled"] = 0
        self.refused("me", 403, "feature_off")

    def test_replay_returns_the_first_answer_marked_replayed(self):
        first = self.ok("capture", "POST", {"business_name": "Replay Shop"}, Idempotency_Key="idem-key-0004")
        again = self.ok("capture", "POST", {"business_name": "Replay Shop"}, Idempotency_Key="idem-key-0004")
        self.assertEqual((first["replayed"], again["replayed"], again["prospect"]), (False, True, first["prospect"]))
        self.refused("capture", 409, "idempotency_conflict", "POST", {"business_name": "Other Shop"}, Idempotency_Key="idem-key-0004")

    def test_missing_idempotency_key_is_400(self):
        self.refused("capture", 400, "bad_request", "POST", {"business_name": "No Key Shop"})


class BodyTests(Base):
    def post(self, raw: bytes, content_type="application/json"):
        self.w.request.method = "POST"
        self.w.request.content_type = content_type
        self.w.request._data = raw
        self.w.request.content_length = len(raw)
        self.w.headers["Idempotency-Key"] = "idem-key-0005"
        out = self.w.api().capture()
        return out.status_code, json.loads(out.data)

    def test_oversize_bad_json_and_wrong_type_are_plain_refusals(self):
        status, out = self.post(b"x" * (33 * 1024))
        self.assertEqual((status, out["code"]), (413, "too_large"))
        status, out = self.post(b"{not json")
        self.assertEqual((status, out["code"]), (400, "bad_request"))
        status, out = self.post(b"[1,2]")
        self.assertEqual((status, out["code"]), (400, "bad_request"))
        status, out = self.post(b"{}", "text/html")
        self.assertEqual((status, out["code"]), (415, "bad_request"))
        self.assertEqual(self.w.prospects(), [])

    def test_text_plain_is_accepted(self):
        status, out = self.post(json.dumps({"business_name": "Plain Shop"}).encode(), "text/plain")
        self.assertEqual((status, out["ok"]), (200, True))

    def test_unknown_fields_are_ignored(self):
        status, out = self.post(json.dumps({"business_name": "Extra Shop", "is_admin": True, "doctype": "User",
                                            "review_status": "Approved", "do_not_contact": 0}).encode())
        self.assertEqual(status, 200)
        row = self.w.row("Sales Prospect", out["data"]["prospect"])
        self.assertEqual((row["review_status"], row["doctype"]), ("Pending", "Sales Prospect"))


class SecretTests(Base):
    def test_an_unexpected_error_is_generic_and_leaks_nothing(self):
        def boom(caller):
            raise RuntimeError(f"db exploded with {self.token}")
        self.w.service.me = boom
        status, out, _h = self.w.call("me")
        self.assertEqual((status, out["code"]), (500, "server_error"))
        self.assertNotIn(self.token, json.dumps(out))
        logged = str(self.w.errors)
        self.assertNotIn(self.token.split(".")[1], logged)

    def test_no_response_ever_contains_the_secret_or_the_hash_or_the_places_key(self):
        secret = self.token.split(".")[1]
        stored = self.w.row("Sales Extension Token", self.tid)["secret_hash"]
        self.w.candidates = [self.w.candidate()]
        seen = [self.w.call("me"), self.w.call("lookup", query={"domain": "x.com"}), self.w.call("lists"),
                self.w.call("resolve", "POST", {"name": "Dhaka Fresh"}),
                self.w.call("capture", "POST", {"business_name": "Secret Shop"}, Idempotency_Key="idem-key-0006")]
        blob = json.dumps(seen, default=str)
        for needle in (secret, stored, "KEY-A", self.w.keys[A]):
            self.assertNotIn(needle, blob)


class DeskTests(Base):
    def setUp(self):
        super().setUp()
        stub = types.ModuleType("reckon_sales_agent.tenant")
        stub.current_company = lambda: {"boss@a.com": A, "rahim@a.com": A, "sara@a.com": A, "bob@b.com": B,
                                        "chief@b.com": B}[self.w.user]
        sys.modules["reckon_sales_agent.tenant"] = stub
        self.w.usage.assert_entitled = lambda company: None

    def desk(self, user, fn, *args, **kw):
        self.w.user = user
        return getattr(self.w.api(), fn)(*args, **kw)

    def test_guests_and_non_sales_agent_users_are_refused(self):
        self.w.add("User", "plain@a.com", enabled=1)
        self.w.roles["plain@a.com"] = ["Desk User"]
        for user in ("Guest", "plain@a.com"):
            with self.assertRaises(self.w.frappe.PermissionError):
                self.desk(user, "status")
            with self.assertRaises(self.w.frappe.PermissionError):
                self.desk(user, "issue_token", "Laptop")

    def test_issue_shows_the_token_once_and_the_listing_never_does(self):
        issued = self.desk("sara@a.com", "issue_token", "Sara's laptop")
        self.assertTrue(issued["token"].startswith("rsl_") and issued["shown_once"])
        listing = self.desk("sara@a.com", "list_tokens")["tokens"]
        self.assertEqual([t["label"] for t in listing], ["Sara's laptop"])
        self.assertNotIn(issued["token"].split(".")[1], json.dumps(listing, default=str))
        # and the issued token really works for the extension, as Company A
        self.w.user = "Guest"
        self.w.bearer(issued["token"])
        self.assertEqual(self.ok("me")["user"], "sara@a.com")

    def test_issue_refuses_a_missing_label_and_a_switched_off_feature(self):
        with self.assertRaises(self.w.frappe.ValidationError):
            self.desk("sara@a.com", "issue_token", "")
        self.w.row("Sales Agent Settings", A)["leadcapture_enabled"] = 0
        with self.assertRaises(self.w.frappe.PermissionError):
            self.desk("sara@a.com", "issue_token", "Laptop")
        self.assertTrue(self.desk("sara@a.com", "status")["enabled"] is False)

    def test_revoke_own_token_and_nobody_elses(self):
        other = self.desk("sara@a.com", "issue_token", "Sara's laptop")
        with self.assertRaises(self.w.frappe.DoesNotExistError):
            self.desk("rahim@a.com", "revoke_token", other["token_id"])
        self.assertEqual(self.desk("sara@a.com", "revoke_token", other["token_id"]), {"revoked": True})
        self.assertEqual(self.desk("rahim@a.com", "revoke_token", self.tid), {"revoked": True})
        self.w.user = "Guest"
        self.refused("me", 401, "invalid_token")

    def test_manager_revokes_everyones_in_the_company_but_not_another_companys(self):
        self.desk("sara@a.com", "issue_token", "Sara's laptop")
        _tb, tid_b = self.w.issue(user="bob@b.com", company=B)
        self.assertEqual({t["user"] for t in self.desk("boss@a.com", "list_tokens", 1)["tokens"]}, {"rahim@a.com", "sara@a.com"})
        with self.assertRaises(self.w.frappe.DoesNotExistError):
            self.desk("boss@a.com", "revoke_token", tid_b)
        self.assertEqual(self.desk("boss@a.com", "revoke_all", "sara@a.com"), {"revoked": 1})
        self.assertEqual(self.desk("boss@a.com", "revoke_all", "bob@b.com"), {"revoked": 0})
        self.assertEqual(self.w.row("Sales Extension Token", tid_b)["status"], "Active")
        with self.assertRaises(self.w.frappe.PermissionError):
            self.desk("rahim@a.com", "revoke_all", "sara@a.com")
        self.assertEqual(self.desk("rahim@a.com", "revoke_all"), {"revoked": 1})

    def test_status_reports_manager_rights(self):
        self.assertEqual(self.desk("boss@a.com", "status")["can_manage"], True)
        self.assertEqual(self.desk("rahim@a.com", "status")["can_manage"], False)


if __name__ == "__main__":
    unittest.main()
