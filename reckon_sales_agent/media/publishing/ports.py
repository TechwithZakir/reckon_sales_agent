"""Ports of the publishing service. Frappe versions are in ``frappe_ports``; tests use in-memory ones."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


@dataclass
class PublishRequest:
    """What a channel needs. ``media`` is filled only when the channel says it needs bytes; it is never persisted."""
    company: str
    caption: str
    link: str = ""
    alt_text: str = ""
    mime_type: str = ""
    media: bytes | None = None
    idempotency_key: str = ""
    account: str = ""


@dataclass
class PublishResult:
    external_id: str
    url: str = ""


class PublishChannel(Protocol):
    needs_bytes: bool

    def publish(self, request: PublishRequest) -> PublishResult:
        """Raise ``ProviderUnavailable``/``Timeout`` for a retryable problem, ``ProviderRejected`` or
        ``ValidationFailed`` for one a person must fix."""


class PublicationRepo(Protocol):
    def create(self, fields: dict) -> str: ...
    def get(self, name: str) -> dict | None: ...
    def update(self, name: str, **fields) -> None: ...
    def find_active_by_key(self, company: str, key: str) -> dict | None: ...
    def claim(self, name: str, from_statuses: tuple[str, ...], now: float) -> bool:
        """Atomic: move to ``publishing`` and count the attempt only if the row is still in one of ``from_statuses``."""
    def list(self, company: str, status: str | None, asset: str | None, limit: int) -> list[dict]: ...
    def due(self, now: float, limit: int) -> list[dict]: ...
    def stale_publishing(self, older_than_epoch: float) -> list[dict]: ...
    def count_since(self, company: str, channel: str, since_epoch: float) -> int:
        """Publications of this Company on this channel claimed since then (published or in flight)."""
    def rows_for_metrics(self, company: str | None) -> list[dict]: ...
    def locked(self, key: str) -> AbstractContextManager: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class PublishPolicy(Protocol):
    def kill_switch(self, company: str) -> bool: ...
    def publishing_enabled(self, company: str) -> bool:
        """The vendor's platform switch for social publishing (Platform Settings ``social_enabled``)."""
    def daily_limit(self, company: str, channel: str) -> int: ...


class ChannelFactory(Protocol):
    def channel_for(self, company: str, channel: str, account: str) -> PublishChannel:
        """Build the channel for an account of this Company. Tokens stay inside the returned object."""
    def account_ok(self, company: str, channel: str, account: str) -> bool:
        """The account exists, belongs to this Company, matches the channel and is enabled."""


Enqueue = Callable[[str, float], None]          # (publication name, delay seconds)
