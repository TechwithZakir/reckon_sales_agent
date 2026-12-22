"""Ports for the Canva services. Frappe versions are in ``frappe_ports``; tests use in-memory ones."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from reckon_sales_agent.contracts.errors import SalesAgentError
from reckon_sales_agent.storage.schema import TokenSet

CONNECTED, NEEDS_RECONNECT, NOT_CONNECTED = "connected", "needs_reconnect", "not_connected"


class CanvaNotConfigured(SalesAgentError):
    """The site has no Canva app keys. Canva is optional: read-only calls report this as a normal answer, real actions
    show the plain message as a clean validation error."""
    code = "canva_not_configured"

    def __init__(self):
        super().__init__("Canva is not set up on this site yet. Ask the system administrator.", "no canva client keys")


@dataclass
class CanvaRecord:
    company: str
    state: str = CONNECTED
    account_label: str = ""
    tokens: TokenSet | None = None


class CanvaConnectionRepo(Protocol):
    def get(self, company: str) -> CanvaRecord | None: ...
    def save_tokens(self, company: str, tokens: TokenSet, connected_by: str, account_label: str) -> None: ...
    def update_tokens(self, company: str, tokens: TokenSet) -> None:
        """Persist rotated tokens (access, refresh, expiry, scopes) in one write."""
    def set_state(self, company: str, state: str, error: str = "") -> None: ...
    def clear(self, company: str) -> None: ...
    def locked(self, company: str) -> AbstractContextManager:
        """Exclusive per-Company lock for token refresh. Held until ``commit`` or the end of the context."""
    def commit(self) -> None: ...


class DesignRepo(Protocol):
    def create(self, fields: dict) -> str: ...
    def get(self, name: str) -> dict | None: ...
    def update(self, name: str, **fields) -> None: ...
    def find_recent(self, company: str, asset: str, revision: int, user: str, since_epoch: float) -> dict | None: ...
    def list(self, company: str, asset: str | None, limit: int) -> list[dict]: ...
    def stale_exporting(self, older_than_epoch: float) -> list[dict]: ...


Enqueue = Callable[[str, str], None]      # (design name, kind)
