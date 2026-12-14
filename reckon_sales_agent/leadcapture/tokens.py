"""Token format, hashing and checks (pure: no Frappe imports).

``rsl_<token_id>.<secret>``: ``token_id`` is 16 hex characters and names the stored record; ``secret`` is 43 URL-safe
characters (256 bits). Only an HMAC-SHA-256 of the secret under a site pepper is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta

PREFIX = "rsl_"
TOKEN_DAYS = 90
MAX_ACTIVE_PER_USER = 10
MAX_HEADER = 200
_ID = re.compile(r"^[0-9a-f]{16}$")
_SECRET = re.compile(r"^[A-Za-z0-9_-]{43}$")


def new_token() -> tuple[str, str, str]:
    """(token_id, secret, full token string). The full string is shown once and never stored."""
    token_id = secrets.token_hex(8)
    secret = secrets.token_urlsafe(32)
    return token_id, secret, f"{PREFIX}{token_id}.{secret}"


def parse_bearer(header) -> tuple[str, str] | None:
    """(token_id, secret) from ``Authorization: Bearer rsl_<id>.<secret>``; None for anything else."""
    if not isinstance(header, str) or not header or len(header) > MAX_HEADER:
        return None
    parts = header.strip().split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].startswith(PREFIX):
        return None
    token_id, dot, secret = parts[1][len(PREFIX):].partition(".")
    if not dot or not _ID.match(token_id) or not _SECRET.match(secret):
        return None
    return token_id, secret


def hash_secret(pepper: bytes, secret: str) -> str:
    return hmac.new(pepper, secret.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_secret(pepper: bytes, secret: str, stored_hash: str | None) -> bool:
    return bool(stored_hash) and hmac.compare_digest(hash_secret(pepper, secret), str(stored_hash))


def pepper_from_conf(conf) -> bytes:
    """The pepper from site config; else derived from the site's ``encryption_key``; else refuse (fail closed)."""
    explicit = (conf.get("leadcapture_token_pepper") or "").strip() if conf else ""
    if explicit:
        return explicit.encode("utf-8")
    key = (conf.get("encryption_key") or "").strip() if conf else ""
    if not key:
        raise RuntimeError("leadcapture needs leadcapture_token_pepper or encryption_key in site config")
    return hmac.new(key.encode("utf-8"), b"reckon-leadcapture-pepper-v1", hashlib.sha256).digest()


def expiry(now: datetime, days: int = TOKEN_DAYS) -> datetime:
    return now + timedelta(days=days)


def is_expired(expires_on, now: datetime) -> bool:
    if not expires_on:
        return True  # a token without an end date is never valid
    if isinstance(expires_on, str):
        expires_on = datetime.fromisoformat(expires_on)
    return expires_on <= now


def days_left(expires_on, now: datetime) -> int:
    if isinstance(expires_on, str):
        expires_on = datetime.fromisoformat(expires_on)
    return max((expires_on - now).days, 0) if expires_on else 0
