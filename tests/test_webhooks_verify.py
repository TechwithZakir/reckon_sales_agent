"""Webhook verifier (design 14.2): signature, timestamp, replay, size, shape. Pure, no Frappe."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.webhooks import verify as wv  # noqa: E402

SECRET = "whsec_test_value"
NOW = 1_800_000_000
BODY = json.dumps({"event_id": "evt_1", "type": "job.completed", "job_id": "JOB-1"}).encode()


def header(secret=SECRET, ts=NOW, body=BODY):
    return wv.header_value(secret, body, ts)


class SignatureTests(unittest.TestCase):
    def test_a_good_request_passes(self):
        parts = wv.verify([SECRET], header(), BODY, now=NOW)
        self.assertEqual(parts.timestamp, NOW)

    def test_both_header_spellings_are_accepted(self):
        sig = wv.sign(SECRET, NOW, BODY)
        for text in (f"ts={NOW};h1={sig}", f"t={NOW},v1={sig}"):
            wv.verify([SECRET], text, BODY, now=NOW)

    def test_a_wrong_secret_or_changed_body_is_refused_with_401(self):
        for secret, body in (("other", BODY), (SECRET, BODY + b" ")):
            with self.assertRaises(wv.WebhookRejected) as ctx:
                wv.verify([SECRET], header(secret=secret), body, now=NOW)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (401, "bad_signature"))

    def test_a_missing_or_garbled_header_is_refused(self):
        for text in (None, "", "nonsense", f"ts={NOW}", "h1=" + "a" * 64, f"ts={NOW};h1=zz", "x" * 5000):
            with self.assertRaises(wv.WebhookRejected) as ctx:
                wv.verify([SECRET], text, BODY, now=NOW)
            self.assertEqual(ctx.exception.status, 401, text)

    def test_the_previous_secret_still_works_during_a_rotation(self):
        wv.verify(["new-secret", SECRET], header(), BODY, now=NOW)

    def test_no_configured_secret_means_the_address_is_off(self):
        with self.assertRaises(wv.WebhookRejected) as ctx:
            wv.verify(["", None], header(), BODY, now=NOW)
        self.assertEqual(ctx.exception.status, 503)

    def test_the_signature_covers_the_timestamp(self):
        sig = wv.sign(SECRET, NOW, BODY)
        with self.assertRaises(wv.WebhookRejected):
            wv.verify([SECRET], f"ts={NOW + 1};h1={sig}", BODY, now=NOW)

    def test_errors_never_contain_the_secret_the_signature_or_the_body(self):
        with self.assertRaises(wv.WebhookRejected) as ctx:
            wv.verify([SECRET], header(secret="other"), BODY, now=NOW)
        shown = f"{ctx.exception} {ctx.exception.public_reason} {ctx.exception.code}"
        for secret in (SECRET, "other", wv.sign("other", NOW, BODY), "evt_1"):
            self.assertNotIn(secret, shown)


class TimestampTests(unittest.TestCase):
    def test_stale_and_future_timestamps_are_refused(self):
        for delta in (-301, 301, -86400):
            with self.assertRaises(wv.WebhookRejected) as ctx:
                wv.verify([SECRET], header(ts=NOW + delta), BODY, now=NOW)
            self.assertEqual(ctx.exception.code, "stale_timestamp")

    def test_the_edge_of_the_window_is_accepted(self):
        wv.verify([SECRET], header(ts=NOW - 300), BODY, now=NOW)


class ReplayTests(unittest.TestCase):
    def test_the_same_request_is_accepted_once(self):
        store = wv.MemoryReplayStore(clock=lambda: NOW)
        wv.verify([SECRET], header(), BODY, now=NOW, replay=store, scope="media")
        with self.assertRaises(wv.WebhookRejected) as ctx:
            wv.verify([SECRET], header(), BODY, now=NOW, replay=store, scope="media")
        self.assertEqual((ctx.exception.status, ctx.exception.code), (409, "replayed"))

    def test_the_same_signature_for_another_provider_is_not_a_replay(self):
        store = wv.MemoryReplayStore(clock=lambda: NOW)
        wv.verify([SECRET], header(), BODY, now=NOW, replay=store, scope="media")
        wv.verify([SECRET], header(), BODY, now=NOW, replay=store, scope="video")

    def test_a_bad_signature_is_never_remembered(self):
        store = wv.MemoryReplayStore(clock=lambda: NOW)
        with self.assertRaises(wv.WebhookRejected):
            wv.verify([SECRET], header(secret="other"), BODY, now=NOW, replay=store)
        wv.verify([SECRET], header(), BODY, now=NOW, replay=store)

    def test_the_nonce_expires_with_the_window(self):
        clock = [NOW]
        store = wv.MemoryReplayStore(clock=lambda: clock[0])
        self.assertTrue(store.first_time("k", 600))
        self.assertFalse(store.first_time("k", 600))
        clock[0] += 601
        self.assertTrue(store.first_time("k", 600))


class SizeTests(unittest.TestCase):
    def test_a_declared_or_actual_oversize_body_is_refused_with_413(self):
        with self.assertRaises(wv.WebhookRejected) as ctx:
            wv.check_size(wv.DEFAULT_MAX_BYTES + 1, None)
        self.assertEqual(ctx.exception.status, 413)
        big = b"x" * (wv.DEFAULT_MAX_BYTES + 1)
        with self.assertRaises(wv.WebhookRejected) as ctx:
            wv.verify([SECRET], header(body=big), big, now=NOW)
        self.assertEqual(ctx.exception.status, 413)

    def test_a_body_at_the_limit_is_fine(self):
        wv.check_size(wv.DEFAULT_MAX_BYTES, b"x" * wv.DEFAULT_MAX_BYTES)


class EnvelopeTests(unittest.TestCase):
    def test_a_good_event_is_parsed(self):
        env = wv.parse_envelope(json.dumps({"event_id": "e1", "type": "done", "job_id": "J-1", "tenant_id": "Acme Ltd".replace(" ", "_"),
                                            "data": {"a": 1}}).encode())
        self.assertEqual((env.event_id, env.type, env.job_id, env.data), ("e1", "done", "J-1", {"a": 1}))

    def test_bad_shapes_are_400_without_echoing_the_input(self):
        cases = [b"not json", b"[]", b'{"type":"x","job_id":"J"}', b'{"event_id":"e","type":"x","job_id":"../../etc"}',
                 b'{"event_id":["e"],"type":"x","job_id":"J"}', b"\xff\xfe", json.dumps({"event_id": "e", "type": "t", "job_id": "J", "data": {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"i": {"j": 1}}}}}}}}}}}).encode()]
        for raw in cases:
            with self.assertRaises(wv.WebhookRejected) as ctx:
                wv.parse_envelope(raw)
            self.assertEqual(ctx.exception.status, 400, raw)
            self.assertNotIn("etc", ctx.exception.public_reason)


if __name__ == "__main__":
    unittest.main()
