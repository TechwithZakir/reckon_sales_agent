"""Canva OAuth per Company: signed state with a one-time nonce, PKCE verifier kept server-side (same design as Drive).

``start`` returns the Canva URL. ``finish`` verifies the signature, expiry and nonce (once), exchanges the code, requires
**every** scope in ``CANVA_SCOPES`` to appear in the token response's ``scope`` (a missing field counts as none) and only
then stores the tokens. If the grant is too small the grant is revoked at Canva (best effort) and nothing is stored.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable

from reckon_sales_agent.contracts.canva import CanvaConnectionView
from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError, ValidationFailed
from reckon_sales_agent.media.canva.credentials import missing_scopes
from reckon_sales_agent.media.canva.ports import CONNECTED, NOT_CONNECTED, CanvaConnectionRepo
from reckon_sales_agent.storage.drive_oauth import STATE_TTL, read_state, sign_state
from reckon_sales_agent.storage.ports import NonceStore
from reckon_sales_agent.storage.schema import TokenSet

BAD_LINK = "The Canva sign-in link is not valid or has expired. Please start again."


class CanvaOAuth:
    def __init__(self, repo: CanvaConnectionRepo, nonces: NonceStore, secret: str, *, authorization_url: Callable,
                 exchange_code: Callable, revoke: Callable[[str], None], account_label: Callable[[str], str],
                 clock: Callable[[], float] = time.time):
        self.repo, self.nonces, self.secret, self.clock = repo, nonces, secret, clock
        self._auth_url, self._exchange, self._revoke, self._label = authorization_url, exchange_code, revoke, account_label

    def start(self, company: str, user: str) -> str:
        if not company or not user:
            raise PermissionDenied("Choose a company first.", "company or user missing")
        nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)      # verifier: 86 chars of A-Za-z0-9-_
        self.nonces.put(nonce, {"c": company, "u": user, "v": verifier}, STATE_TTL)
        state = sign_state({"c": company, "u": user, "n": nonce, "p": "canva"}, self.secret, self.clock())
        return self._auth_url(state=state, code_verifier=verifier)

    def finish(self, state: str, code: str, session_user: str | None = None,
               session_company: str | None = None) -> CanvaConnectionView:
        data = read_state(state, self.secret, self.clock())
        if not data or data.get("p") != "canva" or not code:
            raise ValidationFailed(BAD_LINK, "state invalid", code="oauth_state_invalid")
        stored = self.nonces.pop(str(data.get("n") or ""))                 # one time: a replay finds nothing
        if not stored or stored.get("c") != data.get("c") or stored.get("u") != data.get("u"):
            raise ValidationFailed(BAD_LINK, "nonce unknown", code="oauth_state_invalid")
        company, user = str(data["c"]), str(data["u"])
        if (session_user is not None and session_user != user) or (session_company is not None and session_company != company):
            raise PermissionDenied("This sign-in was started by someone else. Please start again.",
                                   "state bound to a different user or company", code="oauth_state_mismatch")
        tokens = self._exchange(code=code, code_verifier=stored["v"])
        lacking = missing_scopes(tokens.scopes)
        if lacking or not tokens.refresh_token:
            self._best_effort_revoke(tokens)
            if lacking:
                raise ValidationFailed("Canva did not give all the access we need. Please connect again and allow every "
                                       "permission on the Canva screen.", f"scopes missing: {len(lacking)}",
                                       code="oauth_scope_missing")
            raise ValidationFailed("Canva did not allow lasting access. Please connect again.", "no refresh token",
                                   code="oauth_no_refresh")
        label = ""
        try:
            label = self._label(tokens.access_token)
        except SalesAgentError:
            pass
        tokens.account = label
        self.repo.save_tokens(company, tokens, user, label)
        self.repo.commit()
        return CanvaConnectionView(state=CONNECTED, account_label=label)

    def _best_effort_revoke(self, tokens: TokenSet) -> None:
        for token in (tokens.refresh_token, tokens.access_token):
            if token:
                try:
                    self._revoke(token)
                    return
                except Exception:  # noqa: BLE001
                    continue

    def disconnect(self, company: str) -> CanvaConnectionView:
        """Revoke at Canva (best effort), then delete the tokens here whatever Canva said."""
        record = self.repo.get(company)
        if record and record.tokens:
            self._best_effort_revoke(record.tokens)
        self.repo.clear(company)
        self.repo.commit()
        return CanvaConnectionView(state=NOT_CONNECTED)
