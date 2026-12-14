"""Widget visitor tokens and origin rules (design 8.2). Owner: CA3. Our own design: nothing from upstream auth is reused.

Token: ``v1.<base64url(payload)>.<base64url(HMAC-SHA256)>``; payload ``{sid, inbox, iat, exp, tv}``. The key is derived with
HKDF from the site's ``encryption_key`` and the inbox name, so a token minted for one inbox never verifies for another.
``tv`` is compared with the session's ``token_version`` by the caller (revoking = bumping the version). The token travels
in a POST body only, never in a URL, a header or a cookie.

Pure Python except ``revoke_session`` and the default key provider, which import Frappe inside the function.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from reckon_sales_agent.conversations.errors import InvalidToken
from reckon_sales_agent.conversations.types import VisitorClaims

TOKEN_VERSION_TAG = "v1"
TOKEN_LIFETIME = timedelta(hours=24)  # sliding: every refresh issues a new token
TOKEN_HARD_CAP = timedelta(days=30)  # counted from the session's first token
MAX_TOKEN_CHARS = 600
UNIFORM_MESSAGE = "This chat has ended. Please start a new one."
_SESSION_ID = re.compile(r"^[A-Za-z0-9]{24,40}$")
_INBOX = re.compile(r"^[A-Za-z0-9_\-. ]{1,140}$")
_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_WILDCARD_HOST = re.compile(r"^\*\.((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)$")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")

_key_provider: Callable[[], bytes] | None = None


def set_key_provider(provider: Callable[[], bytes] | None) -> None:
    """Tests give a fixed key; production reads the site's encryption key (never logged, never returned)."""
    global _key_provider
    _key_provider = provider


def _site_key() -> bytes:
    if _key_provider is not None:
        return _key_provider()
    import frappe

    key = frappe.local.conf.get("encryption_key") or ""
    if not key:
        raise InvalidToken(UNIFORM_MESSAGE)  # no key, no tokens: fail closed
    return str(key).encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise ValueError("not canonical base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hkdf(ikm: bytes, info: bytes, length: int = 32, salt: bytes = b"rsa-widget-token-v1") -> bytes:
    """HKDF-SHA256 (RFC 5869) extract and expand, one block (length <= 32)."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def _inbox_key(inbox: str) -> bytes:
    return hkdf(_site_key(), b"inbox:" + inbox.encode("utf-8"))


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def issue_token(inbox: str, session_id: str, now: datetime, token_version: int = 1,
                issued_at: datetime | None = None) -> str:
    """A signed token for one visitor session on one inbox. ``issued_at`` stays the session's first time on a refresh."""
    if not _SESSION_ID.match(session_id or "") or not _INBOX.match(inbox or ""):
        raise InvalidToken(UNIFORM_MESSAGE)
    now_u = _utc(now)
    first = _utc(issued_at) if issued_at else now_u
    payload = {"sid": session_id, "inbox": inbox, "iat": int(first.timestamp()),
               "exp": int(min(now_u + TOKEN_LIFETIME, first + TOKEN_HARD_CAP).timestamp()), "tv": int(token_version)}
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = hmac.new(_inbox_key(inbox), f"{TOKEN_VERSION_TAG}.{body}".encode(), hashlib.sha256).digest()
    return f"{TOKEN_VERSION_TAG}.{body}.{_b64(signature)}"


def verify_token(token: str, now: datetime) -> VisitorClaims:
    """Claims of a good token. Forged, expired, malformed and wrong-inbox tokens all raise the same ``InvalidToken``."""
    try:
        if not isinstance(token, str) or len(token) > MAX_TOKEN_CHARS:
            raise ValueError
        tag, body, signature = token.split(".")
        if tag != TOKEN_VERSION_TAG:
            raise ValueError
        payload = json.loads(_unb64(body))
        inbox = payload["inbox"]
        if not isinstance(inbox, str) or not _INBOX.match(inbox):
            raise ValueError
        expected = hmac.new(_inbox_key(inbox), f"{tag}.{body}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(signature)):
            raise ValueError
        sid, iat, exp, tv = payload["sid"], int(payload["iat"]), int(payload["exp"]), int(payload["tv"])
        now_ts = _utc(now).timestamp()
        if not _SESSION_ID.match(str(sid)) or exp <= now_ts or now_ts - iat > TOKEN_HARD_CAP.total_seconds():
            raise ValueError
    except InvalidToken:
        raise
    except Exception:  # noqa: BLE001 - every failure looks the same from outside, on purpose
        raise InvalidToken(UNIFORM_MESSAGE) from None
    return VisitorClaims(inbox=inbox, session_id=sid, token_version=tv,
                         issued_at=datetime.fromtimestamp(iat, timezone.utc),
                         expires_at=datetime.fromtimestamp(exp, timezone.utc))


def revoke_session(company: str, session_id: str) -> None:
    """Bump the session's ``token_version`` so every token issued before now stops working (and block further use)."""
    import frappe

    row = frappe.db.get_value("Conv Visitor Session", {"company": company, "session_id": session_id},
                              ["name", "token_version"], as_dict=True)
    if row:
        frappe.db.set_value("Conv Visitor Session", row.name, "token_version", int(row.token_version or 1) + 1)


# --------------------------------------------------------------------------- origins


def normalise_origin(value: str, allow_wildcard: bool = False) -> str | None:
    """``https://host[:port]`` in lower case, or None for anything else (paths, queries, userinfo, bad hosts, http except local)."""
    text = (value or "").strip().rstrip("/")
    if not text or len(text) > 253 or re.search(r"[\s\"'<>\\]", text):
        return None
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    scheme = (parts.scheme or "").lower()
    if scheme not in ("https", "http") or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        return None
    host = (parts.hostname or "").lower()
    if text.count("://") != 1:
        return None
    if host.startswith("*."):
        if not allow_wildcard or not _WILDCARD_HOST.match(host):
            return None
    elif host == "::1":
        host = "[::1]"
    elif not _HOST.match(host):
        return None
    if scheme == "http" and host not in LOCAL_HOSTS:
        return None  # a public site must use https
    default = 443 if scheme == "https" else 80
    shown_port = f":{port}" if port and port != default else ""
    return f"{scheme}://{host}{shown_port}"


def allowed_list(allowed: str | None) -> list[str]:
    """Normalised origins from the stored text; junk lines are skipped (the settings page rejects them on save)."""
    out: list[str] = []
    for part in re.split(r"[\s,;]+", allowed or ""):
        origin = normalise_origin(part, allow_wildcard=True)
        if origin and origin not in out:
            out.append(origin)
    return out[:50]


def origin_allowed(origin: str | None, allowed: str | None) -> bool:
    """Exact match, or ``https://*.example.com`` for any subdomain (not the bare domain). An empty list is always False."""
    sites = allowed_list(allowed)
    if not sites:
        return False
    given = normalise_origin(origin or "")
    if not given:
        return False
    gscheme, _, grest = given.partition("://")
    for site in sites:
        scheme, _, rest = site.partition("://")
        if site == given:
            return True
        if "*." in rest and scheme == gscheme:
            suffix_host = rest.split(":")[0][1:]  # ".example.com"
            suffix_port = rest.partition(":")[2]
            ghost, _, gport = grest.partition(":")
            if ghost.endswith(suffix_host) and len(ghost) > len(suffix_host) and gport == suffix_port:
                return True
    return False


def frame_ancestors(allowed: str | None) -> str:
    """The source list for ``Content-Security-Policy: frame-ancestors <this>``: the browser enforces the allowlist."""
    sites = allowed_list(allowed)
    return " ".join(sites) if sites else "'none'"
