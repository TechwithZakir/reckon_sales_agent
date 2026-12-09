"""Token freshness, expiry and revocation handling (RSA-601, RSA-608). Pure: the refresher is injected."""

from __future__ import annotations

import time
from collections.abc import Callable

from reckon_sales_agent.contracts.errors import StorageNotConnected
from reckon_sales_agent.storage.drive_errors import MESSAGES, RECONNECT, classify
from reckon_sales_agent.storage.ports import CONNECTED, EXPIRED, REVOKED, ConnectionRepo
from reckon_sales_agent.storage.schema import ConnectionStatus, TokenSet

SKEW_SECONDS = 120


def _needs_reconnect() -> StorageNotConnected:
    return StorageNotConnected(MESSAGES[RECONNECT], "connection needs reconnect", code=RECONNECT)


class CredentialManager:
    def __init__(self, repo: ConnectionRepo, refresher: Callable[[TokenSet], TokenSet],
                 clock: Callable[[], float] = time.time):
        self.repo, self.refresher, self.clock = repo, refresher, clock

    def status(self, company: str) -> ConnectionStatus:
        record = self.repo.get(company)
        if record is None or record.tokens is None:
            return "missing"
        if record.status == REVOKED:
            return "revoked"
        if record.status == EXPIRED:
            return "expired"
        tokens = record.tokens
        if tokens.expires_at and tokens.expires_at <= self.clock() and not tokens.refresh_token:
            return "expired"      # nothing to refresh with: the person must reconnect
        return "connected"

    def tokens_for(self, company: str) -> TokenSet:
        """A usable access token for this Company, refreshed when due. Raises ``StorageNotConnected`` otherwise."""
        state = self.status(company)
        if state != "connected":
            raise StorageNotConnected(MESSAGES[RECONNECT], f"connection {state}", code=RECONNECT if state != "missing"
                                      else "storage_not_connected")
        tokens = self.repo.get(company).tokens
        if tokens.expires_at and tokens.expires_at - SKEW_SECONDS > self.clock():
            return tokens
        try:
            fresh = self.refresher(tokens)
        except Exception as exc:  # noqa: BLE001
            err = classify(exc)
            if err.code == RECONNECT:   # Google says the grant is gone (revoked, password change, expired consent)
                self.repo.set_status(company, REVOKED, err.detail)
                raise _needs_reconnect() from None
            raise err from None
        self.repo.update_access(company, fresh)
        return fresh

    def mark_revoked(self, company: str, detail: str = "") -> None:
        self.repo.set_status(company, REVOKED, detail)

    def mark_ok(self, company: str) -> None:
        self.repo.set_status(company, CONNECTED, "")
