import unittest
from urllib.parse import parse_qs, urlparse

from drive_fakes import Clock, MemConnections, MemFolders, MemNonces

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.storage.drive_oauth import STATE_TTL, DriveOAuth, read_state, sign_state
from reckon_sales_agent.storage.ports import ConnectionRecord
from reckon_sales_agent.storage.schema import DRIVE_SCOPE, TokenSet

SECRET = "unit-test-secret"


class OAuthBase(unittest.TestCase):
    def setUp(self):
        self.repo, self.nonces, self.folders, self.clock = MemConnections(), MemNonces(), MemFolders(), Clock()
        self.exchanged = []
        self.tokens = TokenSet("ya29.ACCESS", "1//REFRESH", self.clock.now + 3600, (DRIVE_SCOPE,))
        self.account = "owner@example.com"
        self.oauth = DriveOAuth(
            self.repo, self.nonces, SECRET, folders=self.folders, clock=self.clock,
            authorization_url=lambda state, code_verifier: f"https://accounts.example/auth?state={state}",
            exchange_code=self._exchange, account_lookup=lambda t: self.account)

    def _exchange(self, code, code_verifier):
        self.exchanged.append((code, code_verifier))
        return TokenSet(self.tokens.access_token, self.tokens.refresh_token, self.tokens.expires_at, self.tokens.scopes)

    def begin(self, company="acme", user="a@acme.com"):
        url = self.oauth.start(company, user)
        return parse_qs(urlparse(url).query)["state"][0]


class OAuthTests(OAuthBase):
    def test_happy_path_stores_tokens_and_returns_none_of_them(self):
        result = self.oauth.finish(self.begin(), "code123", "a@acme.com", "acme")
        self.assertEqual(result, {"connected": True, "account": "owner@example.com"})
        self.assertNotIn("ya29", str(result))
        self.assertEqual(self.repo.rows["acme"].tokens.refresh_token, "1//REFRESH")
        self.assertEqual(self.exchanged[0][0], "code123")
        self.assertGreaterEqual(len(self.exchanged[0][1]), 43)       # PKCE verifier reached the exchange

    def test_state_for_other_user_or_company_rejected(self):
        state = self.begin()
        with self.assertRaises(PermissionDenied):
            self.oauth.finish(state, "c", "mallory@evil.com", "acme")
        state = self.begin()
        with self.assertRaises(PermissionDenied):
            self.oauth.finish(state, "c", "a@acme.com", "beta")
        self.assertNotIn("acme", self.repo.rows)
        self.assertEqual(self.exchanged, [])

    def test_forged_or_tampered_state_rejected(self):
        good = self.begin()
        forged = sign_state({"c": "beta", "u": "a@acme.com", "n": "x"}, "other-secret", self.clock.now)
        tampered = good[:-3] + ("aaa" if not good.endswith("aaa") else "bbb")
        for state in (forged, tampered, "", "garbage", good.split(".")[0]):
            with self.assertRaises(ValidationFailed):
                self.oauth.finish(state, "c", "a@acme.com", "acme")

    def test_state_signed_with_real_secret_but_unknown_nonce_rejected(self):
        state = sign_state({"c": "acme", "u": "a@acme.com", "n": "never-issued"}, SECRET, self.clock.now)
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(state, "c", "a@acme.com", "acme")

    def test_state_cannot_be_replayed(self):
        state = self.begin()
        self.oauth.finish(state, "c", "a@acme.com", "acme")
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(state, "c", "a@acme.com", "acme")

    def test_expired_state_rejected(self):
        state = self.begin()
        self.clock.now += STATE_TTL + 1
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(state, "c", "a@acme.com", "acme")

    def test_missing_code_rejected(self):
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(self.begin(), "", "a@acme.com", "acme")

    def test_scope_not_granted_rejected(self):
        self.tokens.scopes = ("openid",)
        with self.assertRaises(ValidationFailed) as ctx:
            self.oauth.finish(self.begin(), "c", "a@acme.com", "acme")
        self.assertEqual(ctx.exception.code, "oauth_scope_missing")

    def test_only_minimum_scope_is_requested(self):
        self.assertEqual(DRIVE_SCOPE, "https://www.googleapis.com/auth/drive.file")

    def test_reconnect_keeps_old_refresh_token_when_google_omits_it(self):
        self.oauth.finish(self.begin(), "c", "a@acme.com", "acme")
        self.tokens = TokenSet("ya29.NEW", "", self.clock.now + 3600, (DRIVE_SCOPE,))
        self.oauth.finish(self.begin(), "c2", "a@acme.com", "acme")
        self.assertEqual(self.repo.rows["acme"].tokens.refresh_token, "1//REFRESH")

    def test_no_refresh_token_at_all_rejected(self):
        self.tokens = TokenSet("ya29.NEW", "", self.clock.now + 3600, (DRIVE_SCOPE,))
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(self.begin(), "c", "a@acme.com", "acme")

    def test_reconnect_with_other_google_account_drops_old_root(self):
        self.oauth.finish(self.begin(), "c", "a@acme.com", "acme")
        self.repo.set_root("acme", "oldroot123456", "Old")
        self.account = "someone.else@example.com"
        self.oauth.finish(self.begin(), "c2", "a@acme.com", "acme")
        self.assertEqual(self.repo.rows["acme"].root_folder_id, "")

    def test_reconnect_after_revoke_flips_back_to_connected(self):
        self.repo.rows["acme"] = ConnectionRecord("acme", "Revoked", self.tokens)
        self.oauth.finish(self.begin(), "c", "a@acme.com", "acme")
        self.assertEqual(self.repo.rows["acme"].status, "Connected")

    def test_no_secret_in_errors_or_repr(self):
        self.assertNotIn("ya29", repr(self.tokens))
        self.assertNotIn("REFRESH", repr(self.tokens))
        try:
            self.oauth.finish("forged", "c", "a@acme.com", "acme")
        except ValidationFailed as exc:
            self.assertNotIn(SECRET, exc.detail + exc.message_for_user)

    def test_read_state_roundtrip(self):
        state = sign_state({"c": "acme"}, SECRET, 100.0)
        self.assertEqual(read_state(state, SECRET, 101.0)["c"], "acme")
        self.assertIsNone(read_state(state, SECRET, 100.0 + STATE_TTL + 5))


if __name__ == "__main__":
    unittest.main()
