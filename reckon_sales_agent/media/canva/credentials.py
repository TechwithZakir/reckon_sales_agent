"""Canva token freshness with single-use refresh rotation under a per-Company lock (pure; refresher injected).

Canva refresh tokens work once. So: take the lock, re-read the record (another worker may have rotated already),
refresh, **persist the new refresh token and commit**, only then hand out the new access token. If Canva says the
grant is gone, the connection is marked ``needs_reconnect``. Tokens are never logged or put in an error message.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from reckon_sales_agent.contracts.canva import CANVA_SCOPES
from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    SalesAgentError,
    StorageNotConnected,
)
from reckon_sales_agent.media.canva.ports import (
    CONNECTED,
    NEEDS_RECONNECT,
    CanvaConnectionRepo,
)
from reckon_sales_agent.providers.canva import RECONNECT_MESSAGE, CanvaNeedsReconnect
from reckon_sales_agent.storage.drive_errors import scrub
from reckon_sales_agent.storage.schema import TokenSet

SKEW_SECONDS = 120
# Canva documents GET /v1/asset-uploads/{jobId} (polling an upload) as needing ``asset:read``, so it is required on top
# of the frozen contract tuple (canva.dev docs read 2026-12-13; contract change requested from the lead).
REQUIRED_SCOPES = tuple(CANVA_SCOPES) + (("asset:read",) if "asset:read" not in CANVA_SCOPES else ())


def missing_scopes(scopes) -> list[str]:
    return [s for s in REQUIRED_SCOPES if s not in set(scopes or ())]


def not_connected() -> StorageNotConnected:
    return StorageNotConnected("Connect your Canva account first.", "canva not connected", code="canva_not_connected")


def reconnect() -> StorageNotConnected:
    return StorageNotConnected(RECONNECT_MESSAGE, "canva needs reconnect", code="canva_reconnect")


class CanvaCredentials:
    def __init__(self, repo: CanvaConnectionRepo, refresher: Callable[[TokenSet], TokenSet],
                 clock: Callable[[], float] = time.time):
        self.repo, self.refresher, self.clock = repo, refresher, clock

    def state(self, company: str) -> str:
        record = self.repo.get(company)
        if record is None or record.tokens is None:
            return "not_connected"
        return record.state

    def _due(self, tokens: TokenSet) -> bool:
        return not tokens.expires_at or tokens.expires_at - SKEW_SECONDS <= self.clock()

    def access_token(self, company: str) -> str:
        record = self.repo.get(company)
        if record is None or record.tokens is None or record.state == "not_connected":
            raise not_connected()
        if record.state == NEEDS_RECONNECT:
            raise reconnect()
        if not self._due(record.tokens):
            return record.tokens.access_token
        with self.repo.locked(company):
            record = self.repo.get(company)            # re-read under the lock: someone else may have rotated
            if record is None or record.tokens is None:
                raise not_connected()
            if record.state == NEEDS_RECONNECT:
                raise reconnect()
            if not self._due(record.tokens):
                return record.tokens.access_token
            try:
                fresh = self.refresher(record.tokens)
                if missing_scopes(fresh.scopes):
                    raise CanvaNeedsReconnect(RECONNECT_MESSAGE, "scopes reduced on refresh")
            except CanvaNeedsReconnect as exc:
                self.repo.set_state(company, NEEDS_RECONNECT, scrub(exc.detail))
                self.repo.commit()
                raise reconnect() from None
            except ProviderRejected as exc:
                if exc.detail.startswith("refresh response without refresh_token"):
                    self.repo.set_state(company, NEEDS_RECONNECT, scrub(exc.detail))
                    self.repo.commit()
                    raise reconnect() from None
                raise
            except SalesAgentError:
                raise                                  # rate limit or outage: the old tokens are still unspent
            self.repo.update_tokens(company, fresh)
            self.repo.commit()                         # the rotated refresh token is durable before any use
            return fresh.access_token

    def mark_reconnect(self, company: str, detail: str = "") -> None:
        self.repo.set_state(company, NEEDS_RECONNECT, scrub(detail))
        self.repo.commit()


__all__ = ["CanvaCredentials", "missing_scopes", "REQUIRED_SCOPES", "CONNECTED"]
