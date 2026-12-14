"""LC1: the Save to Reckon service on the in-memory site: tokens, tenant isolation, scopes, expiry, revoke, limits, replay,
duplicates, do-not-contact and quota."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from lc_support import A, B, LCWorld  # noqa: E402

from reckon_sales_agent.discovery.normalize import value_hash  # noqa: E402

KEY1, KEY2 = "idem-key-0001", "idem-key-0002"


class Base(unittest.TestCase):
    def setUp(self):
        self.w = LCWorld().standard_site()
        self.w.install()
        self.addCleanup(self.w.uninstall)
        self.w.wire()
        from reckon_sales_agent.leadcapture import errors
        self.S, self.E = self.w.service, errors
        self.token, self.tid = self.w.issue()
        self.w.bearer(self.token)

    def auth(self, token=None):
        return self.S.authenticate(f"Bearer {token or self.token}", "10.0.0.1")

    def refused(self, fn, *args, **kw):
        with self.assertRaises(self.E.CaptureError) as caught:
            fn(*args, **kw)
        return caught.exception

    def save(self, caller=None, key=KEY1, **body):
        body.setdefault("business_name", "Dhaka Fresh Foods")
        return self.S.capture(caller or self.auth(), key, body)


class TokenTests(Base):
    def test_issue_stores_only_a_hash_and_the_secret_is_not_recoverable(self):
        row = self.w.row("Sales Extension Token", self.tid)
        secret = self.token.split(".", 1)[1]
        self.assertNotIn(secret, " ".join(str(v) for v in row.values()))
        self.assertEqual((row["company"], row["user"], row["status"]), (A, "rahim@a.com", "Active"))
        self.assertEqual(row["scopes"], "capture:write lookup:read")
        self.assertIn((row["expires_on"] - self.w.clock).days, (89, 90))  # the fake clock ticks on insert

    def test_good_token_authenticates_and_records_use(self):
        caller = self.auth()
        self.assertEqual((caller.company, caller.user), (A, "rahim@a.com"))
        row = self.w.row("Sales Extension Token", self.tid)
        self.assertEqual((row["use_count"], row["last_used_ip"]), (1, "10.0.0.1"))

    def test_every_bad_token_gets_the_same_answer(self):
        good = self.token
        wrong_secret = good[:-3] + ("aaa" if not good.endswith("aaa") else "bbb")
        unknown = "rsl_" + "0" * 16 + "." + good.split(".")[1]
        for header in (None, "", "Bearer", "Bearer junk", f"Bearer {wrong_secret}", f"Bearer {unknown}", f"Token {good}"):
            err = self.refused(self.S.authenticate, header, "9.9.9.9")
            self.assertEqual((err.status, err.code), (401, "invalid_token"), header)
        messages = {self.refused(self.S.authenticate, h, "9.9.9.9").message
                    for h in (None, f"Bearer {wrong_secret}", f"Bearer {unknown}")}
        self.assertEqual(len(messages), 1)

    def test_expired_token_stops_working_and_is_marked(self):
        self.w.advance(days=91)
        self.assertEqual(self.refused(self.S.authenticate, f"Bearer {self.token}", "").code, "invalid_token")
        self.assertEqual(self.w.row("Sales Extension Token", self.tid)["status"], "Expired")

    def test_a_token_works_on_the_last_day(self):
        self.w.advance(days=89)
        self.assertEqual(self.auth().user, "rahim@a.com")

    def test_revoked_token_stops_at_once(self):
        ctx = {"user": "rahim@a.com", "company": A, "manager": False}
        self.assertEqual(self.S.desk_revoke(ctx, self.tid), {"revoked": True})
        self.assertEqual(self.refused(self.S.authenticate, f"Bearer {self.token}", "").code, "invalid_token")

    def test_token_dies_when_its_user_is_disabled_loses_the_role_or_leaves_the_company(self):
        self.w.row("User", "rahim@a.com")["enabled"] = 0
        self.refused(self.S.authenticate, f"Bearer {self.token}", "")
        self.w.row("User", "rahim@a.com")["enabled"] = 1
        self.assertEqual(self.auth().user, "rahim@a.com")
        self.w.roles["rahim@a.com"] = ["Desk User"]
        self.refused(self.S.authenticate, f"Bearer {self.token}", "")
        self.w.roles["rahim@a.com"] = ["Reckon Sales Agent User"]
        self.w.row("Tenant User Assignment", "TUA-rahim@a.com")["active"] = 0
        self.refused(self.S.authenticate, f"Bearer {self.token}", "")

    def test_the_token_does_not_follow_its_user_to_another_company(self):
        self.w.row("Tenant User Assignment", "TUA-rahim@a.com")["company"] = B
        self.refused(self.S.authenticate, f"Bearer {self.token}", "")

    def test_failed_sign_ins_from_one_address_are_stopped(self):
        for _ in range(30):
            self.refused(self.S.authenticate, "Bearer nope", "7.7.7.7")
        err = self.refused(self.S.authenticate, f"Bearer {self.token}", "7.7.7.7")
        self.assertEqual((err.status, err.code), (429, "rate_limited"))
        self.assertEqual(self.auth().user, "rahim@a.com")  # another address is fine

    def test_ten_active_tokens_at_most(self):
        ctx = {"user": "sara@a.com", "company": A, "manager": False}
        for i in range(10):
            self.S.desk_issue(ctx, f"Laptop {i}")
        self.assertEqual(self.refused(self.S.desk_issue, ctx, "One more").code, "bad_request")

    def test_issue_needs_the_feature_switched_on_and_a_label(self):
        ctx = {"user": "rahim@a.com", "company": A, "manager": False}
        self.assertEqual(self.refused(self.S.desk_issue, ctx, "  ").code, "bad_request")
        self.w.row("Sales Agent Settings", A)["leadcapture_enabled"] = 0
        self.assertEqual(self.refused(self.S.desk_issue, ctx, "Laptop").code, "feature_off")


class GuardTests(Base):
    def test_feature_is_off_by_default_and_refuses_everything(self):
        self.w.row("Sales Agent Settings", A)["leadcapture_enabled"] = 0
        for fn in (lambda c: self.S.me(c), lambda c: self.S.lookup(c, {"domain": "x.com"}), lambda c: self.S.lists(c),
                   lambda c: self.S.capture(c, KEY1, {"business_name": "X"})):
            self.assertEqual(self.refused(fn, self.auth()).code, "feature_off")
        self.assertEqual(self.w.prospects(), [])

    def test_a_company_without_the_setting_row_value_is_off(self):
        del self.w.row("Sales Agent Settings", A)["leadcapture_enabled"]
        self.assertEqual(self.refused(self.S.me, self.auth()).code, "feature_off")

    def test_scope_is_checked_per_function(self):
        self.w.row("Sales Extension Token", self.tid)["scopes"] = "lookup:read"
        caller = self.auth()
        self.S.lookup(caller, {"domain": "x.com"})
        self.assertEqual(self.refused(self.S.capture, caller, KEY1, {"business_name": "X"}).code, "forbidden_scope")
        self.w.row("Sales Extension Token", self.tid)["scopes"] = "capture:write"
        caller = self.auth()
        self.assertEqual(self.refused(self.S.lookup, caller, {"domain": "x.com"}).code, "forbidden_scope")
        self.assertEqual(self.refused(self.S.resolve, caller, {"name": "x"}).code, "forbidden_scope")
        self.assertEqual(self.refused(self.S.lists, caller).code, "forbidden_scope")
        self.assertEqual(self.save(caller)["result"], "created")
        self.w.row("Sales Extension Token", self.tid)["scopes"] = "root:all"
        self.assertEqual(self.refused(self.S.me, self.auth()).code, "forbidden_scope")

    def test_no_subscription_is_refused(self):
        from reckon_sales_agent.usage import NotEntitled

        def deny(company):
            raise NotEntitled("no")
        self.w.entitled = deny
        self.assertEqual(self.refused(self.S.me, self.auth()).code, "not_entitled")

    def test_rate_limit_is_429_with_retry_after_and_counts_per_token(self):
        self.w.frappe.conf["leadcapture_limits"] = {"token": {"capture": [3, 50]}}
        caller = self.auth()
        for i in range(3):
            self.save(caller, key=f"idem-key-100{i}", business_name=f"Shop {i} Ltd")
        err = self.refused(self.save, caller, key="idem-key-1009", business_name="Shop 9 Ltd")
        self.assertEqual((err.status, err.code), (429, "rate_limited"))
        self.assertGreater(err.retry_after, 0)
        other, _ = self.w.issue(user="sara@a.com")
        self.assertEqual(self.save(self.auth(other), key="idem-key-2000", business_name="Shop 10 Ltd")["result"], "created")

    def test_abnormal_burst_revokes_the_token_and_logs_it(self):
        caller = self.auth()
        err = None
        for i in range(30):
            try:
                self.S.capture(caller, f"burst-key-{i:04d}", {"business_name": f"Burst {i} Foods"})
            except self.E.CaptureError as exc:
                err = exc
                break
        self.assertEqual(err.code, "token_revoked_burst")
        self.assertEqual(self.w.row("Sales Extension Token", self.tid)["status"], "Revoked")
        self.assertEqual(self.refused(self.S.authenticate, f"Bearer {self.token}", "").code, "invalid_token")
        self.assertTrue(any(a[1] == "extension_token_revoked" for a in self.w.activity))


class TenantTests(Base):
    def setUp(self):
        super().setUp()
        self.token_b, self.tid_b = self.w.issue(user="bob@b.com", company=B)
        self.w.add("Sales Prospect", company=B, business_name="Dhaka Fresh Foods", city="Dhaka", domain="dhakafresh.example",
                   normalized_phone="+8801711000000", normalized_name="dhaka fresh foods", external_id="ChIJplace0001",
                   source_url="https://www.google.com/maps/place/x", review_status="Pending", source_type="extension",
                   captured_by="bob@b.com")

    def test_lookup_never_shows_another_companys_prospects(self):
        caller = self.auth()
        for params in ({"place_id": "ChIJplace0001"}, {"domain": "dhakafresh.example"}, {"phone": "+8801711000000"},
                       {"name": "Dhaka Fresh Foods", "city": "Dhaka"}, {"source_url": "https://www.google.com/maps/place/x"}):
            out = self.S.lookup(caller, params)
            self.assertEqual((out["already_saved"], out["matches"]), (False, []), params)
        seen = self.S.lookup(self.auth(self.token_b), {"place_id": "ChIJplace0001"})
        self.assertTrue(seen["already_saved"])

    def test_the_same_business_can_be_saved_in_both_companies(self):
        self.assertEqual(self.save(business_name="Dhaka Fresh Foods", place_id="ChIJplace0001")["result"], "created")
        self.assertEqual({p["company"] for p in self.w.prospects() if p.get("captured_by") == "rahim@a.com"}, {A})

    def test_a_company_field_in_the_body_is_ignored(self):
        out = self.save(company=B, business_name="Sneaky Shop")
        self.assertEqual(self.w.row("Sales Prospect", out["prospect"])["company"], A)

    def test_managers_only_reach_their_own_companys_tokens(self):
        boss = {"user": "boss@a.com", "company": A, "manager": True}
        listing = self.S.desk_list(boss, True)["tokens"]
        self.assertEqual({t["token_id"] for t in listing}, {self.tid})
        self.assertEqual(self.refused(self.S.desk_revoke, boss, self.tid_b).code, "not_found")
        self.assertEqual(self.w.row("Sales Extension Token", self.tid_b)["status"], "Active")
        self.assertEqual(self.refused(self.S.desk_revoke, boss, "nonexistent").message,
                         self.refused(self.S.desk_revoke, boss, self.tid_b).message)  # no hint it exists elsewhere
        self.assertEqual(self.S.desk_revoke_all(boss, "bob@b.com"), {"revoked": 0})
        self.assertEqual(self.w.row("Sales Extension Token", self.tid_b)["status"], "Active")

    def test_an_ordinary_user_sees_and_revokes_only_their_own(self):
        _other, other_id = self.w.issue(user="sara@a.com")
        rahim = {"user": "rahim@a.com", "company": A, "manager": False}
        self.assertEqual({t["token_id"] for t in self.S.desk_list(rahim, True)["tokens"]}, {self.tid})  # all_users ignored
        self.assertEqual(self.refused(self.S.desk_revoke, rahim, other_id).code, "not_found")
        self.assertEqual(self.refused(self.S.desk_revoke_all, rahim, "sara@a.com").code, "forbidden_scope")
        boss = {"user": "boss@a.com", "company": A, "manager": True}
        self.assertEqual({t["token_id"] for t in self.S.desk_list(boss, True)["tokens"]}, {self.tid, other_id})
        self.assertEqual(self.S.desk_revoke_all(boss, "sara@a.com"), {"revoked": 1})
        self.assertEqual(self.w.row("Sales Extension Token", other_id)["status"], "Revoked")
        self.assertEqual(self.w.row("Sales Extension Token", self.tid)["status"], "Active")

    def test_listing_never_contains_secrets(self):
        out = self.S.desk_list({"user": "rahim@a.com", "company": A, "manager": False}, False)["tokens"][0]
        self.assertNotIn("secret_hash", out)
        self.assertNotIn(self.token.split(".")[1], str(out))

    def test_idempotency_keys_are_per_company_and_user(self):
        self.save(key=KEY1, business_name="First Shop Ltd")
        self.assertTrue(self.save(key=KEY1, business_name="First Shop Ltd")["replayed"])
        b = self.S.capture(self.auth(self.token_b), KEY1, {"business_name": "First Shop Ltd"})
        self.assertEqual((b["replayed"], b["result"]), (False, "created"))
        self.assertEqual(self.w.row("Sales Prospect", b["prospect"])["company"], B)


class CaptureTests(Base):
    def test_a_manual_capture_creates_a_pending_prospect_with_who_and_when(self):
        out = self.save(website="https://dhakafresh.example/", phone="01711-000000", city="Dhaka", tags=["Dhanmondi", "grocer"],
                        note="Met the owner", page_url="https://dhakafresh.example/about?utm_source=x#top")
        self.assertEqual((out["result"], out["review_status"], out["capture_method"], out["flagged"], out["replayed"]),
                         ("created", "Pending", "manual", False, False))
        row = self.w.row("Sales Prospect", out["prospect"])
        self.assertEqual((row["company"], row["source_type"], row["review_status"], row["capture_method"], row["captured_by"]),
                         (A, "extension", "Pending", "manual", "rahim@a.com"))
        self.assertLessEqual(abs((self.w.clock - row["captured_at"]).total_seconds()), 30)
        self.assertEqual(row["source_url"], "https://dhakafresh.example/about")
        self.assertEqual((row["domain"], row["normalized_phone"], row["tags"]),
                         ("dhakafresh.example", "+8801711000000", "dhanmondi, grocer"))
        self.assertIn("Met the owner", row["review_notes"])
        self.assertTrue(any(a[1] == "prospect_captured_extension" for a in self.w.activity))

    def test_a_reference_capture_takes_website_and_phone_from_places_and_keeps_them_30_days(self):
        self.w.detail = self.w.place_detail()
        out = self.save(place_id="ChIJplace0001")
        self.assertEqual(out["capture_method"], "reference")
        self.assertEqual(self.w.details_calls, [("KEY-A", "ChIJplace0001")])
        row = self.w.row("Sales Prospect", out["prospect"])
        self.assertEqual((row["external_id"], row["website"], row["phone"]),
                         ("ChIJplace0001", "https://dhakafresh.example", "+8801711000000"))
        self.assertIn("website", row["provenance_json"])
        self.assertEqual((row["retention_until"] - self.w.clock.date()).days, 30)

    def test_typed_values_win_over_places_and_carry_no_retention(self):
        self.w.detail = self.w.place_detail()
        out = self.save(place_id="ChIJplace0001", website="https://mine.example", phone="+8801999000111")
        row = self.w.row("Sales Prospect", out["prospect"])
        self.assertEqual((row["website"], row["phone"]), ("https://mine.example", "+8801999000111"))
        self.assertFalse(row.get("provenance_json"))
        self.assertIsNone(row.get("retention_until"))

    def test_places_failure_still_saves_what_was_sent(self):
        from reckon_sales_agent.connectors.base import ConnectorError
        self.w.fail_places = ConnectorError("down", code="upstream_unavailable")
        out = self.save(place_id="ChIJplace0001")
        self.assertEqual((out["result"], out["capture_method"]), ("created", "reference"))
        self.assertIsNone(self.w.row("Sales Prospect", out["prospect"]).get("website"))

    def test_no_company_key_means_no_places_call_but_the_capture_works(self):
        self.w.keys[A] = ""
        self.assertEqual(self.save(place_id="ChIJplace0001")["result"], "created")
        self.assertEqual(self.w.details_calls, [])

    def test_bad_input_is_refused_and_saves_nothing(self):
        caller = self.auth()
        self.w.add("Sales Discovery Campaign", "DISC-OTHER", company=B, campaign_name="Theirs", status="Running")
        bad = ({"business_name": ""}, {"business_name": "X", "website": "http://localhost/"},
               {"business_name": "X", "place_id": "no"}, {"business_name": "X", "email": "nope"},
               {"business_name": "X", "tags": "a,b"}, {"business_name": "X", "page_url": "javascript:1"},
               {"business_name": "X", "discovery_campaign": "DISC-OTHER"})
        for i, body in enumerate(bad):
            self.assertEqual(self.refused(self.S.capture, caller, f"bad-key-{i:04d}", body).code, "bad_request", body)
        self.assertEqual(self.w.prospects(), [])
        self.assertEqual(self.w.rows("Sales Capture Receipt"), [])  # failed attempts leave no receipt

    def test_a_campaign_of_the_own_company_is_accepted(self):
        self.w.add("Sales Discovery Campaign", "DISC-1", company=A, campaign_name="Dhaka grocers", status="Running")
        out = self.save(discovery_campaign="DISC-1")
        self.assertEqual(self.w.row("Sales Prospect", out["prospect"])["discovery_campaign"], "DISC-1")

    def test_html_in_text_is_removed(self):
        out = self.save(business_name="<img src=x onerror=alert(1)>Evil Shop", note="<script>x()</script>hello")
        row = self.w.row("Sales Prospect", out["prospect"])
        self.assertNotIn("<", row["business_name"] + row["review_notes"])


class ReplayTests(Base):
    def test_same_key_same_body_replays_without_a_second_record_or_quota_use(self):
        first = self.save(key=KEY1)
        used = self.w.ledger[A]
        again = self.save(key=KEY1)
        self.assertEqual((again["replayed"], again["prospect"], again["result"]), (True, first["prospect"], "created"))
        self.assertEqual(len(self.w.prospects()), 1)
        self.assertEqual(self.w.ledger[A], used)

    def test_same_key_different_body_is_a_conflict(self):
        self.save(key=KEY1)
        err = self.refused(self.save, key=KEY1, business_name="Another Business Ltd")
        self.assertEqual((err.status, err.code), (409, "idempotency_conflict"))
        self.assertEqual(len(self.w.prospects()), 1)

    def test_replay_works_with_a_second_token_of_the_user_but_not_after_seven_days(self):
        self.save(key=KEY1, city="Dhaka")
        other, _ = self.w.issue()
        self.assertTrue(self.save(self.auth(other), key=KEY1, city="Dhaka")["replayed"])
        self.w.advance(days=8)
        fresh, _ = self.w.issue()
        again = self.save(self.auth(fresh), key=KEY1, city="Dhaka")
        self.assertFalse(again["replayed"])
        self.assertEqual(again["result"], "duplicate")  # the business is already there, so nothing new is made
        self.assertEqual(len(self.w.prospects()), 1)

    def test_key_is_required_and_checked(self):
        for key in (None, "", "short", "has spaces in it", "x" * 90):
            self.assertEqual(self.refused(self.S.capture, self.auth(), key, {"business_name": "X Shop"}).code, "bad_request")

    def test_the_key_itself_is_not_stored(self):
        self.save(key=KEY1)
        self.assertNotIn(KEY1, str(self.w.rows("Sales Capture Receipt")))

    def test_a_receipt_still_pending_asks_the_caller_to_wait(self):
        from reckon_sales_agent.leadcapture import idempotency
        body = {"business_name": "Dhaka Fresh Foods"}
        name = idempotency.receipt_name(A, "rahim@a.com", KEY1)
        self.w.add("Sales Capture Receipt", name, company=A, receipt_key=name, user="rahim@a.com",
                   request_hash=idempotency.request_hash(body), response="", expires_on=self.w.clock.replace(year=2030))
        err = self.refused(self.S.capture, self.auth(), KEY1, body)
        self.assertEqual((err.status, err.retry_after > 0), (429, True))


class DuplicateTests(Base):
    def test_duplicates_by_place_domain_phone_and_name_city_create_nothing_and_cost_nothing(self):
        first = self.save(key=KEY1, place_id="ChIJplace0001", website="https://dhakafresh.example", phone="+8801711000000",
                          city="Dhaka")
        used = self.w.ledger[A]
        cases = ({"place_id": "ChIJplace0001"}, {"website": "https://www.dhakafresh.example/menu"}, {"phone": "01711000000"},
                 {"city": "Dhaka"})
        for i, extra in enumerate(cases):
            out = self.save(key=f"dup-key-{i:04d}", business_name="Dhaka Fresh Foods Ltd", **extra)
            self.assertEqual((out["result"], out["prospect"]), ("duplicate", first["prospect"]), extra)
            self.assertEqual(out["duplicate_of"]["saved_by"]["user"], "rahim@a.com")
        self.assertEqual(self.w.ledger[A], used)
        self.assertEqual(len(self.w.prospects()), 1)

    def test_a_different_business_is_not_a_duplicate(self):
        self.save(key=KEY1, website="https://dhakafresh.example", city="Dhaka")
        self.assertEqual(self.save(key=KEY2, business_name="Chittagong Spices", website="https://spices.example",
                                   city="Chittagong")["result"], "created")

    def test_lookup_reports_who_saved_it_and_how_it_matched(self):
        self.save(place_id="ChIJplace0001", website="https://dhakafresh.example", city="Dhaka")
        out = self.S.lookup(self.auth(), {"place_id": "ChIJplace0001", "domain": "dhakafresh.example"})
        match = out["matches"][0]
        self.assertTrue(out["already_saved"])
        self.assertEqual(set(match["matched_on"]), {"place_id", "domain"})
        self.assertEqual((match["saved_by"]["user"], match["saved_by"]["name"], match["via"]),
                         ("rahim@a.com", "Rahim", "extension"))

    def test_lookup_needs_something_to_look_for(self):
        self.assertEqual(self.refused(self.S.lookup, self.auth(), {}).code, "bad_request")
        self.assertEqual(self.refused(self.S.lookup, self.auth(), {"name": "Only a name"}).code, "bad_request")

    def test_merged_records_are_not_matches(self):
        self.w.add("Sales Prospect", company=A, business_name="Old", domain="old.example", review_status="Merged")
        self.assertFalse(self.S.lookup(self.auth(), {"domain": "old.example"})["already_saved"])


class SuppressionTests(Base):
    def suppress(self, kind, value, company=A):
        self.w.add("Sales Suppression Entry", company=company, active=1, channel="All", value_hash=value_hash(kind, value))

    def test_a_suppressed_phone_is_saved_flagged_and_the_answer_says_so(self):
        self.suppress("Phone", "+8801711000000")
        out = self.save(phone="01711000000")
        self.assertEqual((out["result"], out["flagged"], out["flags"]), ("created", True, ["do_not_contact"]))
        self.assertIn("do-not-contact", out["message"])
        row = self.w.row("Sales Prospect", out["prospect"])
        self.assertEqual((row["do_not_contact"], row["contactability"]), (1, "Suppressed"))

    def test_a_suppressed_website_or_email_is_flagged_too(self):
        self.suppress("Domain", "blocked.example")
        self.suppress("Email", "no@mail.example")
        self.assertTrue(self.save(key=KEY1, website="https://www.blocked.example")["flagged"])
        self.assertTrue(self.save(key=KEY2, business_name="Second Shop", email="no@mail.example")["flagged"])

    def test_another_companys_suppression_does_not_flag(self):
        self.suppress("Phone", "+8801711000000", company=B)
        self.assertFalse(self.save(phone="01711000000")["flagged"])

    def test_lookup_warns_before_saving(self):
        self.suppress("Phone", "+8801711000000")
        self.assertTrue(self.S.lookup(self.auth(), {"phone": "01711000000"})["suppressed"])
        self.assertFalse(self.S.lookup(self.auth(), {"phone": "01799999999"})["suppressed"])

    def test_a_duplicate_of_a_flagged_record_says_so(self):
        self.w.add("Sales Prospect", company=A, business_name="Blocked Shop", domain="blocked.example", do_not_contact=1,
                   review_status="Pending")
        out = self.save(business_name="Blocked Shop Again", website="https://blocked.example")
        self.assertEqual((out["result"], out["flagged"]), ("duplicate", True))


class QuotaTests(Base):
    def test_each_new_record_uses_one_discovery_result_and_the_answer_shows_it(self):
        out = self.save(key=KEY1)
        self.assertEqual((self.w.ledger[A], out["quota"]), (1, {"used": 1, "limit": 1000}))

    def test_when_the_quota_is_used_up_nothing_is_saved_and_google_is_not_asked(self):
        self.w.limit[A] = 1
        self.save(key=KEY1)
        self.w.detail = self.w.place_detail()
        err = self.refused(self.save, key=KEY2, business_name="Second Shop", place_id="ChIJplace0002")
        self.assertEqual((err.status, err.code), (403, "quota_exceeded"))
        self.assertEqual(len(self.w.prospects()), 1)
        self.assertEqual(self.w.details_calls, [])
        self.assertEqual(len(self.w.rows("Sales Capture Receipt")), 1)  # the failed attempt left no receipt

    def test_lookups_lists_and_resolve_do_not_use_quota(self):
        self.w.candidates = [self.w.candidate()]
        caller = self.auth()
        self.S.lookup(caller, {"domain": "x.example"})
        self.S.lists(caller)
        self.S.resolve(caller, {"page_title": "Dhaka Fresh - Google Maps"})
        self.assertEqual(self.w.ledger[A], 0)

    def test_other_companys_quota_is_separate(self):
        self.w.limit[A] = 0
        token_b, _ = self.w.issue(user="bob@b.com", company=B)
        self.assertEqual(self.S.capture(self.auth(token_b), KEY1, {"business_name": "B Shop"})["result"], "created")


class ResolveTests(Base):
    def test_resolve_reads_the_reference_and_returns_candidates_marked_when_already_saved(self):
        self.w.candidates = [self.w.candidate(), self.w.candidate("ChIJplace0002", "Dhaka Fresh Mart")]
        self.save(place_id="ChIJplace0002", business_name="Dhaka Fresh Mart")
        url = "https://www.google.com/maps/place/Dhaka+Fresh/@23.78,90.41,17z/data=!3m1"
        out = self.S.resolve(self.auth(), {"page_url": url, "page_title": "Dhaka Fresh - Google Maps"})
        self.assertEqual(out["reference"]["name"], "Dhaka Fresh")
        self.assertEqual((out["reference"]["lat"], out["reference"]["lng"]), (23.78, 90.41))
        self.assertEqual([c["place_id"] for c in out["candidates"]], ["ChIJplace0001", "ChIJplace0002"])
        self.assertIsNone(out["candidates"][0]["saved"])
        self.assertEqual(out["candidates"][1]["saved"]["via"], "extension")
        self.assertEqual(self.w.search_calls[0][0], "KEY-A")
        self.assertNotIn("website", out["candidates"][0])

    def test_explicit_values_win_over_the_parsed_ones(self):
        self.S.resolve(self.auth(), {"page_url": "https://www.google.com/maps/place/Old/@1.0,2.0,17z", "name": "Typed Name",
                                     "lat": 23.5, "lng": 90.5, "region": "bd"})
        self.assertEqual(self.w.search_calls[0][1:], ("Typed Name", 23.5, 90.5, "BD"))

    def test_without_a_company_key_it_says_so(self):
        self.w.keys[A] = ""
        self.assertEqual(self.refused(self.S.resolve, self.auth(), {"name": "X Shop"}).code, "no_places_key")
        self.assertEqual(self.w.search_calls, [])

    def test_without_a_name_it_asks_for_one(self):
        self.assertEqual(self.refused(self.S.resolve, self.auth(), {"page_url": "https://example.com/"}).code, "bad_request")

    def test_google_trouble_is_a_plain_502(self):
        from reckon_sales_agent.connectors.base import ConnectorError
        self.w.fail_places = ConnectorError("timeout", code="timeout")
        err = self.refused(self.S.resolve, self.auth(), {"name": "X Shop"})
        self.assertEqual((err.status, err.code), (502, "places_unavailable"))
        self.assertNotIn("KEY-A", err.message)

    def test_a_rejected_key_is_a_409_not_a_leak(self):
        from reckon_sales_agent.connectors.base import ConnectorError
        self.w.fail_places = ConnectorError("bad key KEY-A", permanent=True, code="auth")
        err = self.refused(self.S.resolve, self.auth(), {"name": "X Shop"})
        self.assertEqual(err.code, "no_places_key")
        self.assertNotIn("KEY-A", err.message)

    def test_resolve_has_its_own_limit(self):
        self.w.frappe.conf["leadcapture_limits"] = {"token": {"resolve": [2, 20]}}
        for _ in range(2):
            self.S.resolve(self.auth(), {"name": "X Shop"})
        self.assertEqual(self.refused(self.S.resolve, self.auth(), {"name": "X Shop"}).code, "rate_limited")
        self.S.lookup(self.auth(), {"domain": "x.example"})  # other functions still work


class PurgeTests(Base):
    def test_old_receipts_go_and_expired_tokens_are_marked(self):
        self.save(key=KEY1)
        self.w.advance(days=8)
        self.assertEqual(self.S.purge(), {"receipts": 1, "tokens": 0})
        self.assertEqual(self.w.rows("Sales Capture Receipt"), [])
        self.w.advance(days=90)
        self.assertEqual(self.S.purge()["tokens"], 1)
        self.assertEqual(self.w.row("Sales Extension Token", self.tid)["status"], "Expired")
        self.assertEqual(len(self.w.prospects()), 1)  # the saved business stays


class MeAndListsTests(Base):
    def test_me_shows_the_company_limits_and_quota_but_no_secret(self):
        out = self.S.me(self.auth())
        self.assertEqual((out["company"], out["user"], out["places_lookup"], out["api_version"]), (A, "rahim@a.com", True, 1))
        self.assertIn(out["days_left"], (89, 90))
        self.assertEqual(out["quota"], {"used": 0, "limit": 1000})
        self.assertEqual(out["scopes"], ["capture:write", "lookup:read"])
        self.assertNotIn(self.token.split(".")[1], str(out))
        self.assertNotIn("KEY-A", str(out))

    def test_lists_are_the_companys_own(self):
        self.w.add("Sales Prospect", company=A, tags="grocer, dhanmondi", business_name="x")
        self.w.add("Sales Prospect", company=A, tags="grocer", business_name="y")
        self.w.add("Sales Prospect", company=B, tags="secret-tag", business_name="z")
        self.w.add("Sales Discovery Campaign", "DISC-A", company=A, campaign_name="Ours", status="Running")
        self.w.add("Sales Discovery Campaign", "DISC-B", company=B, campaign_name="Theirs", status="Running")
        self.w.add("Sales Discovery Campaign", "DISC-C", company=A, campaign_name="Done", status="Completed")
        out = self.S.lists(self.auth())
        self.assertEqual(out["tags"][0], "grocer")
        self.assertNotIn("secret-tag", out["tags"])
        self.assertEqual(out["campaigns"], [{"id": "DISC-A", "title": "Ours"}])

    def test_desk_status_reports_the_switch_and_whether_a_key_is_set(self):
        out = self.S.desk_status(A, True)
        self.assertEqual((out["enabled"], out["places_key_set"], out["token_days"]), (True, True, 90))


if __name__ == "__main__":
    unittest.main()
