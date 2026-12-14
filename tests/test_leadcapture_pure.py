"""LC1: the pure parts of Save to Reckon (no Frappe): token format, scopes, limits, idempotency keys, input cleaning."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.leadcapture import idempotency, inputs, limits, scopes, tokens  # noqa: E402
from reckon_sales_agent.leadcapture.errors import CaptureError  # noqa: E402

NOW = datetime(2026, 12, 14, 9, 0, 0)
PEPPER = b"pepper"


class TokenTests(unittest.TestCase):
    def test_format_and_parse_round_trip(self):
        token_id, secret, full = tokens.new_token()
        self.assertTrue(full.startswith("rsl_"))
        self.assertEqual(len(token_id), 16)
        self.assertEqual(len(secret), 43)
        self.assertEqual(tokens.parse_bearer(f"Bearer {full}"), (token_id, secret))
        self.assertEqual(tokens.parse_bearer(f"bearer  {full}".replace("  ", " ")), (token_id, secret))

    def test_malformed_headers_are_refused(self):
        _id, _s, full = tokens.new_token()
        for bad in (None, "", "Bearer", f"Token {full}", full, f"Bearer {full} extra", "Bearer rsl_abc.def",
                    f"Bearer {full[:-1]}", f"Bearer {full}x", f"Bearer {full.replace('.', ':')}", "Bearer " + "a" * 500,
                    f"Bearer rsl_{'g' * 16}.{'a' * 43}", 12345):
            self.assertIsNone(tokens.parse_bearer(bad), bad)

    def test_hash_is_peppered_and_constant_time_verified(self):
        _id, secret, _full = tokens.new_token()
        stored = tokens.hash_secret(PEPPER, secret)
        self.assertNotIn(secret, stored)
        self.assertTrue(tokens.verify_secret(PEPPER, secret, stored))
        self.assertFalse(tokens.verify_secret(b"other", secret, stored))
        self.assertFalse(tokens.verify_secret(PEPPER, secret + "x", stored))
        self.assertFalse(tokens.verify_secret(PEPPER, secret, None))
        self.assertFalse(tokens.verify_secret(PEPPER, secret, ""))

    def test_tokens_are_unique_and_long(self):
        seen = {tokens.new_token()[2] for _ in range(200)}
        self.assertEqual(len(seen), 200)

    def test_expiry_is_ninety_days_and_a_missing_date_is_expired(self):
        self.assertEqual(tokens.expiry(NOW), NOW + timedelta(days=90))
        self.assertFalse(tokens.is_expired(NOW + timedelta(seconds=1), NOW))
        self.assertTrue(tokens.is_expired(NOW, NOW))
        self.assertTrue(tokens.is_expired(None, NOW))
        self.assertEqual(tokens.days_left(NOW + timedelta(days=89, hours=3), NOW), 89)

    def test_pepper_comes_from_config_else_encryption_key_else_refuses(self):
        self.assertEqual(tokens.pepper_from_conf({"leadcapture_token_pepper": "abc"}), b"abc")
        derived = tokens.pepper_from_conf({"encryption_key": "k" * 20})
        self.assertEqual(len(derived), 32)
        self.assertNotEqual(derived, b"k" * 20)
        with self.assertRaises(RuntimeError):
            tokens.pepper_from_conf({})


class ScopeTests(unittest.TestCase):
    def test_unknown_scopes_are_dropped(self):
        self.assertEqual(scopes.parse_scopes("capture:write admin:all lookup:read"), ("capture:write", "lookup:read"))
        self.assertEqual(scopes.parse_scopes(None), ())

    def test_each_function_needs_its_scope(self):
        cap, look = ("capture:write",), ("lookup:read",)
        self.assertTrue(scopes.allows(cap, "capture"))
        self.assertFalse(scopes.allows(look, "capture"))
        for fn in ("lookup", "resolve", "lists"):
            self.assertTrue(scopes.allows(look, fn))
            self.assertFalse(scopes.allows(cap, fn))
        self.assertTrue(scopes.allows(cap, "me") and scopes.allows(look, "me"))
        self.assertFalse(scopes.allows((), "me"))
        self.assertFalse(scopes.allows(scopes.ALL_SCOPES, "delete_everything"))

    def test_roles(self):
        self.assertTrue(scopes.may_use({"Reckon Sales Agent User"}))
        self.assertFalse(scopes.may_use({"Guest", "Desk User"}))
        self.assertFalse(scopes.may_manage({"Reckon Sales Agent User"}))
        self.assertTrue(scopes.may_manage({"Reckon Sales Agent Manager"}))


class LimitTests(unittest.TestCase):
    def setUp(self):
        self.t = 1_800_000_000.0
        self.c = limits.MemoryCounters(lambda: self.t)

    def call(self, kind="capture", token="tok1", company="Acme"):
        limits.enforce(self.c, token_id=token, company=company, kind=kind, ts=self.t)

    def test_capture_hour_limit_is_429_with_retry_after_to_the_end_of_the_hour(self):
        self.t = (self.t // 3600) * 3600 + 10
        c = limits.MemoryCounters(lambda: self.t)
        for i in range(60):  # a new minute every 15 calls keeps the burst check quiet
            if i and i % 15 == 0:
                self.t += 60
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t)
        self.t += 60
        with self.assertRaises(CaptureError) as caught:
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t)
        self.assertEqual((caught.exception.status, caught.exception.code), (429, "rate_limited"))
        self.assertGreater(caught.exception.retry_after, 0)
        self.assertLessEqual(caught.exception.retry_after, 3601)

    def test_the_company_limit_holds_across_tokens(self):
        custom = limits.merged_limits({"company": {"capture": [5, 50]}, "token": {"capture": [100, 500]}})
        c = limits.MemoryCounters(lambda: self.t)
        for i in range(5):
            limits.enforce(c, token_id=f"tok{i}", company="Acme", kind="capture", ts=self.t, limits=custom)
        with self.assertRaises(CaptureError) as caught:
            limits.enforce(c, token_id="tok-new", company="Acme", kind="capture", ts=self.t, limits=custom)
        self.assertEqual(caught.exception.code, "rate_limited")
        limits.enforce(c, token_id="tok-new", company="Other", kind="capture", ts=self.t, limits=custom)  # other Company unaffected

    def test_a_new_hour_starts_clean(self):
        custom = limits.merged_limits({"token": {"capture": [2, 50]}})
        c = limits.MemoryCounters(lambda: self.t)
        for _ in range(2):
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t, limits=custom)
        with self.assertRaises(CaptureError):
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t, limits=custom)
        self.t += 3700
        limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t, limits=custom)

    def test_daily_limit(self):
        custom = limits.merged_limits({"token": {"capture": [1000, 3]}})
        c = limits.MemoryCounters(lambda: self.t)
        for _ in range(3):
            self.t += 70
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t, limits=custom)
        self.t += 70
        with self.assertRaises(CaptureError) as caught:
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t, limits=custom)
        self.assertGreater(caught.exception.retry_after, 0)

    def test_burst_of_captures_in_one_minute_is_flagged_for_revoking(self):
        c = limits.MemoryCounters(lambda: self.t)
        with self.assertRaises(limits.Burst):
            for _ in range(limits.BURST_CAPTURES_PER_MINUTE + 1):
                limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t)

    def test_burst_of_requests_in_one_minute_is_flagged(self):
        c = limits.MemoryCounters(lambda: self.t)
        with self.assertRaises(limits.Burst):
            for _ in range(limits.BURST_REQUESTS_PER_MINUTE + 1):
                limits.enforce(c, token_id="t", company="C", kind="request", ts=self.t)

    def test_normal_use_never_bursts(self):
        c = limits.MemoryCounters(lambda: self.t)
        for _ in range(limits.BURST_CAPTURES_PER_MINUTE):
            limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t)

    def test_bad_overrides_are_ignored(self):
        merged = limits.merged_limits({"token": {"capture": ["x", 5], "nope": [1, 1]}, "zzz": {"capture": [1, 1]}, "company": 7})
        self.assertEqual(merged, limits.DEFAULT_LIMITS)
        self.assertEqual(limits.merged_limits("junk"), limits.DEFAULT_LIMITS)

    def test_remaining_counts_down(self):
        c = limits.MemoryCounters(lambda: self.t)
        limits.enforce(c, token_id="t", company="C", kind="capture", ts=self.t)
        rest = limits.remaining(c, "t", self.t)
        self.assertEqual((rest["capture_hour"], rest["capture_day"]), (59, 499))


class IdempotencyTests(unittest.TestCase):
    def test_key_format(self):
        for good in ("a" * 8, "123e4567-e89b-12d3-a456-426614174000", "key_with-dash99"):
            self.assertTrue(idempotency.valid_key(good))
        for bad in (None, "", "short", "a" * 81, "has space 123", "semi;colon1", "ünicode123", 12345678):
            self.assertFalse(idempotency.valid_key(bad), bad)

    def test_receipt_name_is_scoped_and_hides_the_key(self):
        a = idempotency.receipt_name("Acme", "u@a.com", "key-12345678")
        self.assertNotIn("key-12345678", a)
        self.assertNotEqual(a, idempotency.receipt_name("Other", "u@a.com", "key-12345678"))
        self.assertNotEqual(a, idempotency.receipt_name("Acme", "v@a.com", "key-12345678"))
        self.assertEqual(a, idempotency.receipt_name("Acme", "u@a.com", "key-12345678"))

    def test_request_hash_ignores_key_order_only(self):
        self.assertEqual(idempotency.request_hash({"a": 1, "b": 2}), idempotency.request_hash({"b": 2, "a": 1}))
        self.assertNotEqual(idempotency.request_hash({"a": 1}), idempotency.request_hash({"a": 2}))


class InputTests(unittest.TestCase):
    def test_text_loses_tags_and_control_characters(self):
        self.assertEqual(inputs.clean_text("<b>Dhaka</b>\x00 Fresh\n\tFoods <script>x</script>", 100), "Dhaka Fresh Foods x")
        self.assertEqual(inputs.clean_text("a" * 500, 20), "a" * 20)
        self.assertEqual(inputs.clean_text(["x"], 20), "")
        self.assertEqual(inputs.clean_text(None, 20), "")

    def test_urls(self):
        self.assertEqual(inputs.clean_url("https://shop.example.com/a?b=1"), "https://shop.example.com/a?b=1")
        self.assertEqual(inputs.clean_url(""), "")
        self.assertEqual(inputs.clean_url(None), "")
        for bad in ("javascript:alert(1)", "ftp://example.com", "file:///etc/passwd", "http://localhost/x", "http://127.0.0.1/",
                    "http://10.0.0.5/", "http://169.254.169.254/latest", "http://[::1]/", "https://user:pw@example.com/",
                    "http://intranet/", "http://printer.local/", "https://exa mple.com", "https://example.com/\x00",
                    "https://example.com:99999/", 5, "//example.com"):
            with self.assertRaises(CaptureError, msg=bad):
                inputs.clean_url(bad)

    def test_tracking_is_stripped_and_the_place_path_kept(self):
        url = "https://www.google.com/maps/place/Dhaka+Fresh/@23.78,90.41,17z?utm_source=x&gclid=abc&hl=en&entry=ttu#frag"
        self.assertEqual(inputs.clean_url(url, strip_tracking=True),
                         "https://www.google.com/maps/place/Dhaka+Fresh/@23.78,90.41,17z?hl=en&entry=ttu")

    def test_a_very_long_maps_address_keeps_the_place_part(self):
        url = "https://www.google.com/maps/place/Dhaka+Fresh/@23.78,90.41,17z/data=" + "!4m" * 600
        out = inputs.clean_url(url, 1000, strip_tracking=True)
        self.assertTrue(out.endswith("@23.78,90.41,17z"))
        with self.assertRaises(CaptureError):
            inputs.clean_url("https://example.com/" + "a" * 1100, 1000, strip_tracking=True)

    def test_other_fields(self):
        self.assertEqual(inputs.clean_email(" Sales@Acme.COM "), "sales@acme.com")
        self.assertEqual(inputs.clean_email(""), "")
        with self.assertRaises(CaptureError):
            inputs.clean_email("not-an-email")
        self.assertEqual(inputs.clean_phone("+880 1711-000000"), "+880 1711-000000")
        with self.assertRaises(CaptureError):
            inputs.clean_phone("call me")
        self.assertEqual(inputs.clean_place_id("ChIJabcdefgh"), "ChIJabcdefgh")
        for bad in ("short", "has space in it", "x" * 301, 5):
            with self.assertRaises(CaptureError):
                inputs.clean_place_id(bad)
        self.assertEqual(inputs.clean_tags(["B", "b", " <i>c</i> ", ""]), ["b", "c"])
        self.assertEqual(len(inputs.clean_tags([f"t{i}" for i in range(50)])), 10)
        with self.assertRaises(CaptureError):
            inputs.clean_tags("a,b")
        self.assertEqual(inputs.clean_float("23.5", -90, 90, "latitude"), 23.5)
        for bad in ("abc", 91, float("nan")):
            with self.assertRaises(CaptureError):
                inputs.clean_float(bad, -90, 90, "latitude")
        self.assertEqual(inputs.clean_region("bd"), "BD")
        self.assertIsNone(inputs.clean_region("bangladesh"))
        with self.assertRaises(CaptureError):
            inputs.clean_label("   ")
        self.assertEqual(len(inputs.clean_label("x" * 200)), 60)


if __name__ == "__main__":
    unittest.main()
