"""Reusable webhook verifier (design 14.2). Pure Python: no Frappe, no network, easy to test.

Every inbound provider callback must pass these checks, in this order, before anything is read or acted on:

1. request-size limit (checked from the declared length first, then on the bytes actually read);
2. signature: HMAC-SHA256 over ``"<timestamp>:<raw body>"`` using the secret for that provider, compared in constant
   time. Several secrets may be given so a secret can be rotated without downtime. The raw bytes are verified, never
   a parsed and re-serialised copy;
3. timestamp: must be within ``tolerance`` seconds of now (past or future), which bounds how long a captured request
   is useful;
4. replay: the same valid signature is accepted once inside the tolerance window (a short-lived nonce store).

Header format (both common spellings are accepted): ``ts=1700000000;h1=<hex>`` or ``t=1700000000,v1=<hex>``.
More than one ``h1``/``v1`` value is allowed (key rotation at the sender).

Errors are ``WebhookRejected`` carrying a safe public reason and an HTTP status. Neither the secret, the signature nor
the body is ever put in an error, so a caller can log ``str(error)`` safely.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

DEFAULT_TOLERANCE_SECONDS = 300
DEFAULT_MAX_BYTES = 256 * 1024
MAX_HEADER_CHARS = 1024
MAX_JSON_DEPTH = 8
_HEX = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9_\-.:]{1,140}$")


class WebhookRejected(Exception):
    """A callback that must not be acted on. ``public_reason`` is safe to send back; ``code`` is for the logs."""

    def __init__(self, status: int, code: str, public_reason: str):
        super().__init__(f"{code}")
        self.status, self.code, self.public_reason = status, code, public_reason


class ReplayStore(Protocol):
    def first_time(self, key: str, ttl_seconds: int) -> bool:
        """Remember ``key`` for ``ttl_seconds``. True when it was not seen before (atomic set-if-absent)."""


class MemoryReplayStore:
    """In-process store for tests and single-process use. Production uses a shared (Redis) store."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._seen: dict[str, float] = {}
        self._clock = clock

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        now = self._clock()
        self._seen = {k: t for k, t in self._seen.items() if t > now}
        if key in self._seen:
            return False
        self._seen[key] = now + ttl_seconds
        return True


@dataclass(frozen=True)
class SignatureParts:
    timestamp: int
    signatures: tuple[str, ...]


def _bytes(value: str | bytes) -> bytes:
    return value if isinstance(value, bytes) else str(value).encode("utf-8")


def sign(secret: str | bytes, timestamp: int, body: bytes) -> str:
    """The signature a sender computes. Used by tests and by our own fakes."""
    return hmac.new(_bytes(secret), str(int(timestamp)).encode() + b":" + body, hashlib.sha256).hexdigest()


def header_value(secret: str | bytes, body: bytes, timestamp: int | None = None) -> str:
    ts = int(time.time() if timestamp is None else timestamp)
    return f"ts={ts};h1={sign(secret, ts, body)}"


def parse_header(value: str | None) -> SignatureParts:
    if not value or len(value) > MAX_HEADER_CHARS:
        raise WebhookRejected(401, "signature_missing", "The request is not signed.")
    timestamp: int | None = None
    sigs: list[str] = []
    for part in re.split(r"[;,]", value):
        key, _, val = part.strip().partition("=")
        key, val = key.strip().lower(), val.strip().lower()
        if key in ("ts", "t") and val.isdigit() and len(val) <= 11:
            timestamp = int(val)
        elif key in ("h1", "v1") and _HEX.match(val):
            sigs.append(val)
    if timestamp is None or not sigs:
        raise WebhookRejected(401, "signature_malformed", "The request is not signed correctly.")
    return SignatureParts(timestamp, tuple(sigs[:4]))


def check_size(declared_length: int | None, body: bytes | None, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
    """Refuse before reading when the declared size is too big, and again on what was actually received."""
    if declared_length is not None and declared_length > max_bytes:
        raise WebhookRejected(413, "too_large", "The request is too large.")
    if body is not None and len(body) > max_bytes:
        raise WebhookRejected(413, "too_large", "The request is too large.")


def verify(secrets: Iterable[str | bytes], header: str | None, body: bytes, *, now: float | None = None,
           tolerance: int = DEFAULT_TOLERANCE_SECONDS, replay: ReplayStore | None = None, scope: str = "",
           max_bytes: int = DEFAULT_MAX_BYTES) -> SignatureParts:
    """Raise ``WebhookRejected`` unless the request is correctly signed, fresh and not a replay. Returns the parts."""
    check_size(None, body, max_bytes)
    keys = [s for s in secrets if s]
    if not keys:
        raise WebhookRejected(503, "not_configured", "This address is not switched on.")
    parts = parse_header(header)
    current = time.time() if now is None else now
    if abs(current - parts.timestamp) > tolerance:
        raise WebhookRejected(401, "stale_timestamp", "The request is too old.")
    good = False
    for secret in keys:
        expected = sign(secret, parts.timestamp, body)
        for given in parts.signatures:
            if hmac.compare_digest(expected, given):  # no early exit on the first match: constant work per pair
                good = True
    if not good:
        raise WebhookRejected(401, "bad_signature", "The signature is not valid.")
    if replay is not None:
        nonce = hashlib.sha256((scope + ":" + parts.signatures[0]).encode()).hexdigest()
        if not replay.first_time("rsa_wh_nonce:" + nonce, max(tolerance * 2, 60)):
            raise WebhookRejected(409, "replayed", "This request was already received.")
    return parts


@dataclass(frozen=True)
class EventEnvelope:
    """The event contract (docs/architecture/contracts.md section 10), reduced to what a handler may rely on."""
    event_id: str
    type: str
    occurred_at: str
    job_id: str
    tenant_id: str | None
    provider_job_id: str | None
    data: dict


def _depth_ok(value, level: int = 0) -> bool:
    if level > MAX_JSON_DEPTH:
        return False
    if isinstance(value, dict):
        return all(_depth_ok(v, level + 1) for v in value.values())
    if isinstance(value, list):
        return all(_depth_ok(v, level + 1) for v in value)
    return True


def parse_envelope(body: bytes) -> EventEnvelope:
    """Parse the verified body. A shape problem is a 400 with a safe message, never an exception with the body in it."""
    try:
        raw = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise WebhookRejected(400, "bad_json", "The request could not be read.") from None
    if not isinstance(raw, dict) or not _depth_ok(raw):
        raise WebhookRejected(400, "bad_shape", "The request could not be read.")

    def text(key: str, required: bool = True) -> str | None:
        value = raw.get(key)
        if value in (None, ""):
            if required:
                raise WebhookRejected(400, f"missing_{key}", "The request is missing something.")
            return None
        if not isinstance(value, str) or not _ID.match(value):
            raise WebhookRejected(400, f"bad_{key}", "The request has a value that cannot be used.")
        return value

    event_id = text("event_id")
    kind = text("type")
    job_id = text("job_id")
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    occurred = raw.get("occurred_at")
    return EventEnvelope(event_id=event_id or "", type=kind or "", job_id=job_id or "",
                         occurred_at=str(occurred)[:40] if occurred else "", tenant_id=text("tenant_id", False),
                         provider_job_id=text("provider_job_id", False), data=data)


__all__ = ["WebhookRejected", "ReplayStore", "MemoryReplayStore", "SignatureParts", "EventEnvelope", "sign",
           "header_value", "parse_header", "check_size", "verify", "parse_envelope", "DEFAULT_TOLERANCE_SECONDS",
           "DEFAULT_MAX_BYTES"]
