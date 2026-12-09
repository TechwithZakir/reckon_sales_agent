"""Google Drive OAuth per Company (RSA-601). Pure logic: signed state, one-time nonce, PKCE, no Frappe, no SDK.

* ``start`` returns the Google URL. The ``state`` is signed and names the Company, user and a one-time nonce;
  the nonce (with the PKCE verifier) is held server-side only.
* ``finish`` rejects a bad signature, expiry, a replayed or unknown nonce, and any mismatch between the state and
  the person and Company the *server* resolved for this request. Tokens are saved encrypted by the repo and
  are never returned.
Scope: ``drive.file`` only (see ``schema.DRIVE_SCOPE`` and docs/storage-drive.md).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.storage.ports import CONNECTED, ConnectionRepo, FolderRepo, NonceStore
from reckon_sales_agent.storage.schema import DRIVE_SCOPE, TokenSet

STATE_TTL = 600


def sign_state(data: dict, secret: str, now: float | None = None) -> str:
    body = dict(data, exp=int((now or time.time()) + STATE_TTL))
    raw = base64.urlsafe_b64encode(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).decode().rstrip("=")
    mac = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{mac}"


def read_state(state: str, secret: str, now: float | None = None) -> dict | None:
    raw, _, mac = (state or "").partition(".")
    expected = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not raw or not hmac.compare_digest(mac, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    except ValueError:
        return None
    if not isinstance(data, dict) or int(data.get("exp") or 0) < (now or time.time()):
        return None
    return data


class DriveOAuth:
    def __init__(self, repo: ConnectionRepo, nonces: NonceStore, secret: str, *, authorization_url: Callable,
                 exchange_code: Callable, account_lookup: Callable[[TokenSet], str],
                 folders: FolderRepo | None = None, clock: Callable[[], float] = time.time):
        self.repo, self.nonces, self.secret, self.folders = repo, nonces, secret, folders
        self._auth_url, self._exchange, self._account = authorization_url, exchange_code, account_lookup
        self.clock = clock

    def start(self, company: str, user: str) -> str:
        nonce = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(64)
        self.nonces.put(nonce, {"c": company, "u": user, "v": verifier}, STATE_TTL)
        state = sign_state({"c": company, "u": user, "n": nonce}, self.secret, self.clock())
        return self._auth_url(state=state, code_verifier=verifier)

    def finish(self, state: str, code: str, session_user: str, session_company: str) -> dict:
        """Complete the connection. ``session_user`` and ``session_company`` come from the server session."""
        data = read_state(state, self.secret, self.clock())
        if not data or not code:
            raise ValidationFailed("The Google sign-in link is not valid or has expired. Please start again.",
                                   "state invalid", code="oauth_state_invalid")
        stored = self.nonces.pop(str(data.get("n") or ""))      # one time use: a replay finds nothing
        if not stored or stored.get("c") != data.get("c") or stored.get("u") != data.get("u"):
            raise ValidationFailed("The Google sign-in link is not valid or has expired. Please start again.",
                                   "nonce unknown", code="oauth_state_invalid")
        if data["u"] != session_user or data["c"] != session_company:
            raise PermissionDenied("This sign-in was started by someone else. Please start again.",
                                   "state bound to a different user or company", code="oauth_state_mismatch")
        tokens = self._exchange(code=code, code_verifier=stored["v"])
        if DRIVE_SCOPE not in tokens.scopes:
            raise ValidationFailed("Google Drive access was not granted. Please try again and allow access.",
                                   "scope missing", code="oauth_scope_missing")
        existing = self.repo.get(session_company)
        if not tokens.refresh_token and existing and existing.tokens and existing.tokens.refresh_token:
            tokens.refresh_token = existing.tokens.refresh_token    # Google omits it on a repeat grant
        if not tokens.refresh_token:
            raise ValidationFailed("Google did not allow lasting access. Remove the app from your Google account "
                                   "permissions and connect again.", "no refresh token", code="oauth_no_refresh")
        tokens.account = self._account(tokens)
        if existing and existing.tokens and existing.tokens.account and existing.tokens.account != tokens.account:
            # A different Google account: the old root and folder ids do not exist there.
            self.repo.set_root(session_company, "", "")
            if self.folders:
                self.folders.delete_all(session_company)
        self.repo.save_tokens(session_company, tokens, session_user)
        self.repo.set_status(session_company, CONNECTED, "")
        return {"connected": True, "account": tokens.account}
