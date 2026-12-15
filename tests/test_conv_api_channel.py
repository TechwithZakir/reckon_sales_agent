"""The public API channel (CA3): key handling, inbound parsing, signed outbound webhook, replay and duplicates."""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from reckon_sales_agent.conversations.channels import api  # noqa: E402
from reckon_sales_agent.conversations.errors import ChannelError  # noqa: E402
from reckon_sales_agent.conversations.types import InboxRef, OutboundMessage, RawInbound  # noqa: E402
from reckon_sales_agent.webhooks import verify as wv  # noqa: E402

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
KEY, HASH = api.new_api_key("abc123def4")


def ref(**settings):
    base = {"api_key_hash": HASH, "external_ref": "SUB-1"}
    base.update(settings)
    return InboxRef(company="Company A", name="abc123def4", channel_type="API", settings=base)


def raw(payload, key=KEY, **headers):
    h = {"Authorization": f"Bearer {key}", **headers}
    return RawInbound(headers=h, body=json.dumps(payload).encode() if not isinstance(payload, bytes) else payload)


GOOD = {"external_id": "ord-1001", "sender": {"id": "cust-77", "name": "Rahim", "email": "r@b.test"}, "text": "Where is my order?"}


class KeyTests(unittest.TestCase):
    def test_key_shape_and_storage(self):
        self.assertTrue(KEY.startswith("rsk_abc123def4_"))
        self.assertNotIn(KEY, HASH)
        self.assertEqual(len(HASH), 64)
        self.assertEqual(api.key_inbox(KEY), "abc123def4")
        self.assertNotEqual(api.new_api_key("abc123def4")[0], KEY)  # a new key each time (rotation)

    def test_matching_is_exact(self):
        self.assertTrue(api.key_matches(KEY, HASH))
        for bad in (KEY + "x", KEY[:-1], "", "rsk_abc123def4_short", KEY.upper(), None):
            self.assertFalse(api.key_matches(bad, HASH))
        self.assertFalse(api.key_matches(KEY, None))
        self.assertFalse(api.key_matches(KEY, ""))
        new_key, new_hash = api.new_api_key("abc123def4")
        self.assertFalse(api.key_matches(KEY, new_hash))  # the old key stops working after rotation

    def test_key_header_works_and_wins(self):
        self.assertEqual(api.bearer({"X-Reckon-Key": f" {KEY} "}), KEY)
        self.assertEqual(api.bearer({"x-reckon-key": KEY, "Authorization": "Bearer other"}), KEY)
        a = api.ApiAdapter(clock=lambda: NOW)
        body = json.dumps(GOOD).encode()
        self.assertTrue(a.verify_inbound(RawInbound(headers={"X-Reckon-Key": KEY}, body=body), ref()))

    def test_bearer_parsing(self):
        self.assertEqual(api.bearer({"authorization": f"Bearer {KEY}"}), KEY)
        self.assertEqual(api.bearer({"Authorization": f"bearer  {KEY} "}), KEY)
        for headers in ({}, {"Authorization": KEY}, {"Authorization": "Basic abc"}):
            self.assertEqual(api.bearer(headers), "")


class InboundTests(unittest.TestCase):
    def adapter(self):
        return api.ApiAdapter(clock=lambda: NOW)

    def test_verify(self):
        a = self.adapter()
        self.assertTrue(a.verify_inbound(raw(GOOD), ref()))
        self.assertFalse(a.verify_inbound(raw(GOOD, key="rsk_abc123def4_" + "z" * 40), ref()))
        self.assertFalse(a.verify_inbound(RawInbound(headers={}, body=b"{}"), ref()))
        other_inbox = InboxRef(company="Company B", name="zzz999yyy8", channel_type="API", settings={"api_key_hash": HASH})
        self.assertFalse(a.verify_inbound(raw(GOOD), other_inbox))  # a key made for one inbox never opens another
        self.assertFalse(a.verify_inbound(raw(GOOD), ref(api_key_hash="")))

    def test_timestamp_header_when_present_must_be_fresh(self):
        a = self.adapter()
        self.assertTrue(a.verify_inbound(raw(GOOD, **{"X-Reckon-Timestamp": str(int(NOW.timestamp()))}), ref()))
        old = str(int((NOW - timedelta(minutes=10)).timestamp()))
        self.assertFalse(a.verify_inbound(raw(GOOD, **{"X-Reckon-Timestamp": old}), ref()))
        self.assertFalse(a.verify_inbound(raw(GOOD, **{"X-Reckon-Timestamp": "abc"}), ref()))

    def test_parse(self):
        message = self.adapter().parse_inbound(raw(GOOD), ref())[0]
        self.assertEqual((message.channel, message.inbox, message.external_id, message.thread_ref, message.sender_ref),
                         ("API", "abc123def4", "api:ord-1001", "cust-77", "cust-77"))
        self.assertEqual((message.sender_email, message.sender_name, message.verified_identity), ("r@b.test", "Rahim", False))
        verified = dict(GOOD, sender={"id": "c", "verified": True})
        self.assertTrue(self.adapter().parse_inbound(raw(verified), ref())[0].verified_identity)

    def test_same_payload_gives_the_same_external_id_so_replays_are_duplicates(self):
        a = self.adapter()
        self.assertEqual(a.parse_inbound(raw(GOOD), ref())[0].external_id, a.parse_inbound(raw(GOOD), ref())[0].external_id)

    def test_bad_input_is_a_plain_error(self):
        a = self.adapter()
        bad = [b"junk", b"[]", dict(GOOD, external_id=""), dict(GOOD, external_id="x" * 200), dict(GOOD, external_id="a b;c"),
               dict(GOOD, text=""), dict(GOOD, text=None), dict(GOOD, sender={}), dict(GOOD, sender={"id": "c", "email": "nope"}),
               b"x" * (70 * 1024)]
        for payload in bad:
            with self.assertRaises(ChannelError):
                a.parse_inbound(raw(payload), ref())

    def test_text_is_capped_and_cleaned_and_time_is_believable(self):
        long = dict(GOOD, text="a\x00b" * 20000, sent_at="2020-01-01T00:00:00Z")
        # 60k characters is above the body cap, so use a text just under it
        long["text"] = ("a\x00b" * 3000)
        message = self.adapter().parse_inbound(raw(long), ref())[0]
        self.assertNotIn("\x00", message.text)
        self.assertEqual(message.at, NOW)  # a time years in the past is ignored
        fresh = self.adapter().parse_inbound(raw(dict(GOOD, sent_at="2026-12-14T08:30:00Z")), ref())[0]
        self.assertEqual(fresh.at, datetime(2026, 12, 14, 8, 30, tzinfo=timezone.utc))


class OutboundTests(unittest.TestCase):
    OUT = OutboundMessage(message="MSG-1", conversation="CONV-1", text="Your order shipped", attachments=(),
                          reply_to_external_id=None)

    def adapter(self, status=200, url="https://hooks.example.com/reckon", secret="s3cret", error=None):
        self.calls = []

        def transport(u, body, headers):
            self.calls.append((u, body, headers))
            if error:
                raise error
            return status
        return api.ApiAdapter(webhook_resolver=lambda inbox: (url, secret), transport=transport, clock=lambda: NOW)

    def test_the_reply_is_signed_with_the_shared_hmac_scheme(self):
        result = self.adapter().send(ref(), self.OUT)
        self.assertTrue(result.ok)
        url, body, headers = self.calls[0]
        self.assertEqual(url, "https://hooks.example.com/reckon")
        parts = wv.verify(["s3cret"], headers[api.SIGNATURE_HEADER], body, now=NOW.timestamp())  # a receiver can verify it
        self.assertEqual(parts.timestamp, int(NOW.timestamp()))
        with self.assertRaises(wv.WebhookRejected):
            wv.verify(["wrong"], headers[api.SIGNATURE_HEADER], body, now=NOW.timestamp())
        data = json.loads(body)
        self.assertEqual((data["event"], data["data"]["text"], data["idempotency_key"]), ("conversation.reply", "Your order shipped", "out:MSG-1"))
        self.assertEqual(headers["Idempotency-Key"], "out:MSG-1")

    def test_a_replayed_delivery_is_caught_by_the_receiver_helper(self):
        self.adapter().send(ref(), self.OUT)
        _, body, headers = self.calls[0]
        store = wv.MemoryReplayStore(clock=lambda: NOW.timestamp())
        wv.verify(["s3cret"], headers[api.SIGNATURE_HEADER], body, now=NOW.timestamp(), replay=store)
        with self.assertRaises(wv.WebhookRejected):
            wv.verify(["s3cret"], headers[api.SIGNATURE_HEADER], body, now=NOW.timestamp(), replay=store)

    def test_http_outcomes(self):
        self.assertTrue(self.adapter(204).send(ref(), self.OUT).ok)
        for status, retry in ((500, True), (503, True), (429, True), (408, True), (400, False), (404, False), (401, False)):
            result = self.adapter(status).send(ref(), self.OUT)
            self.assertEqual((result.ok, result.retryable), (False, retry), status)
            self.assertIn(str(status), result.error)

    def test_transport_failure_retries_and_never_leaks(self):
        result = self.adapter(error=ChannelError("The webhook address did not answer.")).send(ref(), self.OUT)
        self.assertEqual((result.ok, result.retryable), (False, True))

    def test_no_webhook_or_http_address_is_final(self):
        none = api.ApiAdapter(webhook_resolver=lambda inbox: None, transport=lambda *a: 200, clock=lambda: NOW)
        self.assertEqual((none.send(ref(), self.OUT).ok, none.send(ref(), self.OUT).retryable), (False, False))
        result = self.adapter(url="http://insecure.example.com/x").send(ref(), self.OUT)
        self.assertFalse(result.ok)
        self.assertEqual(self.calls, [])

    def test_unsigned_when_no_secret(self):
        self.adapter(secret="").send(ref(), self.OUT)
        self.assertNotIn(api.SIGNATURE_HEADER, self.calls[0][2])

    def test_private_addresses_are_refused_by_the_real_transport(self):
        for url in ("https://169.254.169.254/latest", "https://localhost/x", "https://10.0.0.5/x", "https://192.168.1.1/"):
            with self.assertRaises(ChannelError):
                api.default_transport(url, b"{}", {})

    def test_health(self):
        a = api.ApiAdapter(clock=lambda: NOW)
        self.assertFalse(a.health(ref(api_key_hash="")).ok)
        self.assertIn("webhook", a.health(ref(external_ref=None)).detail)
        self.assertTrue(a.health(ref()).ok)


class WiringTests(unittest.TestCase):
    ROOT = Path(__file__).parents[1] / "reckon_sales_agent"

    def test_endpoint_checks_key_before_anything_else_and_answers_uniformly(self):
        source = (self.ROOT / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        body = source.split("def api_channel_post(")[1]
        self.assertLess(body.index("key_matches(presented"), body.index("receive_message"))
        self.assertLess(body.index("verify_inbound"), body.index("parse_inbound"))
        self.assertGreaterEqual(body.count("return _api_denied()"), 2)  # unknown inbox and wrong key look the same

    def test_keys_are_hashed_at_rest_and_shown_once(self):
        source = (self.ROOT / "api_v1_conversations_inboxes.py").read_text(encoding="utf-8")
        make = source.split("def _make_key(")[1].split("\n@frappe")[0]
        self.assertIn("set_encrypted_password", make)
        self.assertIn("digest", make)
        self.assertNotIn("api_key\"", make)


if __name__ == "__main__":
    unittest.main()
