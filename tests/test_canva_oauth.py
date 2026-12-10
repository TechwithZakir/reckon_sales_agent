import threading
import unittest
from urllib.parse import parse_qs, urlparse

from canva_world import SECRET, MemCanvaConnections, _Nonces, new_world
from test_canva_client import Http, Resp

from reckon_sales_agent.contracts.canva import CANVA_SCOPES
from reckon_sales_agent.contracts.errors import (
    PermissionDenied,
    ProviderRejected,
    StorageNotConnected,
    ValidationFailed,
)
from reckon_sales_agent.media.canva.credentials import CanvaCredentials
from reckon_sales_agent.media.canva.oauth import CanvaOAuth
from reckon_sales_agent.providers.canva import CanvaAuth, CanvaNeedsReconnect, code_challenge
from reckon_sales_agent.storage.drive_oauth import sign_state
from reckon_sales_agent.storage.schema import TokenSet


class Base(unittest.TestCase):
    def setUp(self):
        self.now = 1_000_000.0
        self.conns, self.nonces, self.revoked, self.exchanged = MemCanvaConnections(), _Nonces(), [], []
        self.grant = TokenSet("ACCESS-1", "REFRESH-1", self.now + 14400, CANVA_SCOPES)
        self.oauth = CanvaOAuth(self.conns, self.nonces, SECRET, authorization_url=lambda state, code_verifier: f"https://c/a?state={state}",
                                exchange_code=self._exchange, revoke=self.revoked.append, account_label=lambda t: "Ann",
                                clock=lambda: self.now)

    def _exchange(self, code, code_verifier):
        self.exchanged.append((code, code_verifier))
        return TokenSet(self.grant.access_token, self.grant.refresh_token, self.grant.expires_at, self.grant.scopes)

    def begin(self, company="acme", user="a@acme.com"):
        return parse_qs(urlparse(self.oauth.start(company, user)).query)["state"][0]


class StateTests(Base):
    def test_pkce_challenge_matches_rfc7636_vector(self):
        self.assertEqual(code_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
                         "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")

    def test_happy_path_stores_encrypted_fields_only_and_returns_no_token(self):
        view = self.oauth.finish(self.begin(), "code1")
        self.assertEqual((view.state, view.account_label), ("connected", "Ann"))
        self.assertNotIn("ACCESS", view.model_dump_json())
        self.assertEqual(self.conns.rows["acme"].tokens.refresh_token, "REFRESH-1")
        self.assertGreaterEqual(len(self.exchanged[0][1]), 43)              # verifier reached the exchange, S256 length rules

    def test_nonce_is_one_time(self):
        state = self.begin()
        self.oauth.finish(state, "c")
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(state, "c")
        self.assertEqual(len(self.exchanged), 1)

    def test_forged_tampered_expired_and_wrong_purpose_states(self):
        good = self.begin()
        forged = sign_state({"c": "beta", "u": "a", "n": "x", "p": "canva"}, "other", self.now)
        drive_state = sign_state({"c": "acme", "u": "a@acme.com", "n": "x"}, SECRET, self.now)
        for state in (forged, drive_state, good[:-3] + "aaa", "", "junk"):
            with self.assertRaises(ValidationFailed):
                self.oauth.finish(state, "c")
        self.now += 601
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(good, "c")
        self.assertEqual(self.exchanged, [])

    def test_session_mismatch_refused_before_exchange(self):
        state = self.begin()
        with self.assertRaises(PermissionDenied):
            self.oauth.finish(state, "c", session_user="mallory", session_company="acme")
        self.assertEqual(self.exchanged, [])
        self.assertNotIn("acme", self.conns.rows)


class ScopeTests(Base):
    def test_fewer_scopes_refused_nothing_stored_and_grant_revoked(self):
        self.grant.scopes = CANVA_SCOPES[:-1]
        with self.assertRaises(ValidationFailed) as ctx:
            self.oauth.finish(self.begin(), "c")
        self.assertEqual(ctx.exception.code, "oauth_scope_missing")
        self.assertNotIn("acme", self.conns.rows)
        self.assertEqual(self.revoked, ["REFRESH-1"])

    def test_missing_scope_field_counts_as_no_scopes(self):
        self.grant.scopes = ()
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(self.begin(), "c")
        self.assertNotIn("acme", self.conns.rows)

    def test_extra_scopes_are_fine_and_missing_refresh_token_refused(self):
        self.grant.scopes = CANVA_SCOPES + ("asset:read",)
        self.oauth.finish(self.begin(), "c")
        self.grant.refresh_token = ""
        with self.assertRaises(ValidationFailed):
            self.oauth.finish(self.begin(), "c")

    def test_scopes_come_from_token_json_in_the_real_auth(self):
        def auth(body):
            http = Http(Resp(200, body))
            return CanvaAuth("id", "secret", "https://site/cb", CANVA_SCOPES, http, clock=lambda: 10.0), http
        full = {"access_token": "A", "refresh_token": "R", "expires_in": 14400, "scope": " ".join(CANVA_SCOPES)}
        a, http = auth(full)
        tokens = a.exchange_code("code", "verifier" * 8)
        self.assertEqual((set(tokens.scopes), tokens.expires_at), (set(CANVA_SCOPES), 10.0 + 14400))
        method, url, kw = http.requests[0]
        self.assertTrue(kw["headers"]["Authorization"].startswith("Basic "))
        self.assertIn("code_verifier=", kw["data"])
        self.assertIn("grant_type=authorization_code", kw["data"])
        a, _ = auth({k: v for k, v in full.items() if k != "scope"})
        self.assertEqual(a.exchange_code("c", "v").scopes, ())                       # absent: nothing proven
        a, _ = auth({**full, "scope": "asset:write"})
        self.assertEqual(a.exchange_code("c", "v").scopes, ("asset:write",))
        a, _ = auth({k: v for k, v in full.items() if k != "expires_in"})
        with self.assertRaises(ProviderRejected):
            a.exchange_code("c", "v")

    def test_authorization_url_is_pkce_s256_with_all_scopes(self):
        a = CanvaAuth("cid", "sec", "https://site/cb", CANVA_SCOPES, Http())
        query = parse_qs(urlparse(a.authorization_url("STATE", "v" * 50)).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["scope"][0].split(), list(CANVA_SCOPES))
        self.assertNotIn("sec", str(query))


class RefreshAndRevokeTests(Base):
    def test_invalid_grant_on_refresh_marks_needs_reconnect(self):
        world = new_world(self)
        world.rotator.fail = CanvaNeedsReconnect("reconnect", "invalid_grant")
        world.conns.rows["acme"].tokens.expires_at = world.cclock.now - 1
        with self.assertRaises(StorageNotConnected) as ctx:
            world.credentials.access_token("acme")
        self.assertEqual(ctx.exception.code, "canva_reconnect")
        self.assertEqual(world.conns.rows["acme"].state, "needs_reconnect")
        world.rotator.fail = None
        with self.assertRaises(StorageNotConnected):                 # stays down until the person reconnects
            world.credentials.access_token("acme")
        self.assertEqual(world.rotator.count, 0)

    def test_disconnect_revokes_and_deletes_even_when_revoke_fails(self):
        self.oauth.finish(self.begin(), "c")
        def boom(token):
            raise RuntimeError("canva down")
        self.oauth._revoke = boom
        view = self.oauth.disconnect("acme")
        self.assertEqual(view.state, "not_connected")
        self.assertIsNone(self.conns.rows["acme"].tokens)

    def test_disconnect_revokes_refresh_token(self):
        self.oauth.finish(self.begin(), "c")
        self.oauth.disconnect("acme")
        self.assertEqual(self.revoked, ["REFRESH-1"])


class RotationTests(unittest.TestCase):
    def test_new_refresh_token_is_persisted_and_committed_before_the_access_token_is_used(self):
        w = new_world(self)
        w.conns.rows["acme"].tokens.expires_at = w.cclock.now + 10          # inside the skew: due
        order = []
        original_commit = w.conns.commit
        w.conns.commit = lambda: (order.append(("commit", list(w.conns.persisted))), original_commit())
        token = w.credentials.access_token("acme")
        self.assertEqual(token, "access-1")
        self.assertEqual(w.conns.rows["acme"].tokens.refresh_token, "refresh-1")
        self.assertEqual(order[0][1][-1], ("refresh-1", "access-1"))        # saved before the commit that precedes use
        self.assertEqual(w.credentials.access_token("acme"), "access-1")    # fresh now: no second refresh
        self.assertEqual(w.rotator.count, 1)

    def test_concurrent_callers_refresh_once_under_the_lock(self):
        w = new_world(self)
        w.conns.rows["acme"].tokens.expires_at = w.cclock.now - 5
        results, errors = [], []

        def run():
            try:
                results.append(w.credentials.access_token("acme"))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=run) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual((errors, set(results), w.rotator.count), ([], {"access-1"}, 1))

    def test_refresh_without_new_refresh_token_needs_reconnect(self):
        w = new_world(self)
        w.conns.rows["acme"].tokens.expires_at = w.cclock.now - 5
        w.rotator.fail = ProviderRejected("x", "refresh response without refresh_token")
        with self.assertRaises(StorageNotConnected):
            w.credentials.access_token("acme")
        self.assertEqual(w.conns.rows["acme"].state, "needs_reconnect")

    def test_temporary_outage_keeps_the_unspent_tokens(self):
        from reckon_sales_agent.contracts.errors import ProviderUnavailable
        w = new_world(self)
        w.conns.rows["acme"].tokens.expires_at = w.cclock.now - 5
        w.rotator.fail = ProviderUnavailable("down")
        with self.assertRaises(ProviderUnavailable):
            w.credentials.access_token("acme")
        self.assertEqual((w.conns.rows["acme"].state, w.conns.rows["acme"].tokens.refresh_token), ("connected", "refresh-0"))

    def test_scopes_reduced_by_refresh_needs_reconnect(self):
        w = new_world(self)
        w.conns.rows["acme"].tokens.expires_at = w.cclock.now - 5
        orig = w.rotator.refresh
        w.credentials.refresher = lambda t: (lambda f: (setattr(f, "scopes", ("asset:write",)), f)[1])(orig(t))
        with self.assertRaises(StorageNotConnected):
            w.credentials.access_token("acme")
        self.assertEqual(w.conns.rows["acme"].state, "needs_reconnect")

    def test_credentials_class_is_company_scoped(self):
        w = new_world(self, companies=("acme",))
        cred = CanvaCredentials(w.conns, w.rotator.refresh, w.cclock)
        with self.assertRaises(StorageNotConnected):
            cred.access_token("beta")


if __name__ == "__main__":
    unittest.main()
