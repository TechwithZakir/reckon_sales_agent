"""Idempotency-Key rules (pure)."""

from __future__ import annotations

import hashlib
import json
import re

KEEP_DAYS = 7
_KEY = re.compile(r"^[A-Za-z0-9_-]{8,80}$")


def valid_key(key) -> bool:
    return isinstance(key, str) and bool(_KEY.match(key))


def receipt_name(company: str, user: str, key: str) -> str:
    """Record name for one (Company, user, key): a hash, so the key itself is not stored."""
    return hashlib.sha256(f"{company}\x1f{user}\x1f{key}".encode()).hexdigest()[:40]


def request_hash(body: dict) -> str:
    """Stable digest of the request body, to tell a true replay from a reused key with different content."""
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
