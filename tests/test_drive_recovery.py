import hashlib
import os
import tempfile
import unittest

from drive_fakes import FakeHttpError, RefreshError, make_world

from reckon_sales_agent.contracts.errors import (
    ProviderUnavailable,
    StorageNotConnected,
    StorageUploadFailed,
)
from reckon_sales_agent.storage.drive_errors import MESSAGES, classify, scrub, with_retry
from reckon_sales_agent.storage.schema import TokenSet


class CredentialTests(unittest.TestCase):
    def test_valid_token_is_used_without_refresh(self):
        calls = []
        service, conn, *_ = make_world(refresher=lambda t: calls.append(1) or t)
        self.assertEqual(service.credentials.tokens_for("acme").access_token, "access-acme")
        self.assertEqual(calls, [])

    def test_expired_access_token_is_refreshed_and_saved(self):
        def refresher(tokens):
            return TokenSet("access-acme!2", tokens.refresh_token, clock.now + 3600, tokens.scopes, tokens.account)
        service, conn, _f, _d, clock = make_world(refresher=refresher)
        clock.now += 4000
        self.assertEqual(service.credentials.tokens_for("acme").access_token, "access-acme!2")
        self.assertEqual(conn.rows["acme"].tokens.access_token, "access-acme!2")
        self.assertEqual(service.connection_status("acme"), "connected")

    def test_revoked_token_flips_to_needs_reconnect_and_blocks(self):
        def refresher(tokens):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")
        service, conn, _f, drives, clock = make_world(refresher=refresher)
        clock.now += 4000
        with self.assertRaises(StorageNotConnected) as ctx:
            service.ensure_folder("acme", "brand_assets", None)
        self.assertEqual(ctx.exception.code, "reconnect")
        self.assertEqual(service.connection_status("acme"), "revoked")
        self.assertEqual(conn.rows["acme"].status, "Revoked")
        self.assertEqual(drives["acme"].files, {})                       # nothing was attempted
        with self.assertRaises(StorageNotConnected):
            service.upload("acme", __file__, None, "key-12345678", "text/plain", "0" * 64)

    def test_transient_refresh_failure_does_not_revoke(self):
        def refresher(tokens):
            raise FakeHttpError(503)
        service, conn, _f, _d, clock = make_world(refresher=refresher)
        clock.now += 4000
        with self.assertRaises(StorageUploadFailed):
            service.credentials.tokens_for("acme")
        self.assertEqual(service.connection_status("acme"), "connected")

    def test_expired_without_refresh_token_is_expired(self):
        service, conn, _f, _d, clock = make_world()
        conn.rows["acme"].tokens.refresh_token = ""
        clock.now += 4000
        self.assertEqual(service.connection_status("acme"), "expired")
        with self.assertRaises(StorageNotConnected):
            service.credentials.tokens_for("acme")

    def test_missing_connection(self):
        service, *_ = make_world(("acme",))
        self.assertEqual(service.connection_status("other"), "missing")
        with self.assertRaises(StorageNotConnected):
            service.credentials.tokens_for("other")

    def test_a_401_during_a_call_asks_to_reconnect(self):
        service, conn, _f, drives, _c = make_world()
        service.select_root("acme")
        drives["acme"].fail_upload = [FakeHttpError(401, "Invalid Credentials")]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.png")
            with open(path, "wb") as handle:
                handle.write(b"abc")
            folder = service.ensure_folder("acme", "brand_assets", None)
            with self.assertRaises(StorageNotConnected) as ctx:
                service.upload("acme", path, folder, "key-12345678", "image/png", hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(ctx.exception.code, "reconnect")


class ClassifyTests(unittest.TestCase):
    def test_each_failure_has_a_recovery_and_plain_message(self):
        cases = {
            (FakeHttpError(404), "choose_folder"), (FakeHttpError(401), "reconnect"), (FakeHttpError(403, "forbidden"), "reconnect"),
            (FakeHttpError(403, "storageQuotaExceeded"), "free_space"), (FakeHttpError(429), "retry_later"),
            (FakeHttpError(403, "userRateLimitExceeded"), "retry_later"), (FakeHttpError(503), "retry_later"),
            (ConnectionError("reset"), "retry_later"), (RefreshError("invalid_grant"), "reconnect"),
            (ValueError("odd"), "fix_file"),
        }
        for exc, code in cases:
            err = classify(exc)
            self.assertEqual(err.code, code, repr(exc))
            self.assertEqual(err.message_for_user, MESSAGES[code])
            self.assertNotRegex(err.message_for_user, r"\d{3}|Http|Traceback")

    def test_scrub_removes_tokens_and_signed_urls(self):
        text = ("Bearer ya29.a0AfH6SMB-secret failed access_token=abc123 refresh_token=1//0gXYZ "
                "https://x.example/d?sig=SIGNED&alt=media client_secret=GOCSPX-1")
        out = scrub(text)
        for leak in ("ya29", "abc123", "1//0g", "SIGNED", "GOCSPX"):
            self.assertNotIn(leak, out)

    def test_detail_never_carries_tokens(self):
        err = classify(FakeHttpError(500, "token=SECRETVALUE Bearer ya29.zzz"))
        self.assertNotIn("SECRETVALUE", err.detail)
        self.assertNotIn("ya29", err.detail)

    def test_retry_is_bounded_and_backs_off(self):
        sleeps, calls = [], []

        def always_down():
            calls.append(1)
            raise FakeHttpError(503)
        with self.assertRaises(StorageUploadFailed):
            with_retry(always_down, attempts=4, sleep=sleeps.append)
        self.assertEqual((len(calls), sleeps), (4, [1.0, 2.0, 4.0]))

    def test_non_transient_errors_are_not_retried(self):
        calls = []

        def gone():
            calls.append(1)
            raise FakeHttpError(404)
        with self.assertRaises(StorageUploadFailed):
            with_retry(gone, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_rate_limit_is_typed_retryable(self):
        self.assertIsInstance(classify(FakeHttpError(429)), ProviderUnavailable)


if __name__ == "__main__":
    unittest.main()
