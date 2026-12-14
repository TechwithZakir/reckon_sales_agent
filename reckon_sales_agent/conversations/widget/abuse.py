"""Widget abuse controls: spam score, layered rate limits, IP hashing, old session purge (design 8.2). Owner: CA3.

Everything that decides is pure or takes a counter backend, so it is testable without Frappe. IPs are never stored or
logged: only an HMAC with a daily-rotating salt is kept, for the counters and the session row.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Protocol

from reckon_sales_agent.conversations.widget import session as _session

MAX_MESSAGE_CHARS = 2000
SPAM_HIDE = 0.6   # at or above: the message is held back and the session is watched
SPAM_BLOCK = 0.85  # at or above: the session is blocked
MIN_TYPING_MS = 400  # a human cannot write a sentence faster than this
SESSION_RETENTION_DAYS = 90  # design 16
IP_HASH_RETENTION_DAYS = 30

# kind -> (per IP-hash, per session, per Company) per window; window seconds. A Widget Config can lower the "send"/"open" caps.
DEFAULT_LIMITS: dict[str, dict] = {
    "open": {"ip": 20, "session": None, "company": 600, "window": 3600},
    "send": {"ip": 60, "session": 30, "company": 3000, "window": 3600},
    "poll": {"ip": 20000, "session": 1500, "company": 200000, "window": 3600},
    "preauth": {"ip": 30000, "session": None, "company": None, "window": 3600},  # every token-bearing call, before the token is read
    "attach": {"ip": 12, "session": 9, "company": 300, "window": 3600},
    "csat": {"ip": 10, "session": None, "company": 500, "window": 3600},
    "transcript": {"ip": 4, "session": 2, "company": 100, "window": 86400},
    "api": {"ip": 6000, "session": None, "company": 60000, "window": 3600},
    "typing": {"ip": 600, "session": 300, "company": 30000, "window": 3600},
    "seen": {"ip": 600, "session": 300, "company": 30000, "window": 3600},
}
LINK = re.compile(r"(?:https?://|www\.)\S+", re.I)
SPAM_PHRASES = (
    "free money", "click here", "make money fast", "crypto giveaway", "guaranteed income", "work from home and earn",
    "seo services", "buy followers", "casino", "viagra", "loan approved", "whatsapp me on", "telegram me",
    "প্রতারণা", "টাকা কামাই করুন", "বিনামূল্যে জিতুন", "লটারি জিতেছেন",
)


class CounterBackend(Protocol):
    def hit(self, key: str, ttl_seconds: int) -> int:
        """Add one to ``key`` (created with ``ttl_seconds`` on first use) and return the new count."""


class MemoryCounters:
    """Process-local counters for tests and single-process use."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._data: dict[str, tuple[int, float]] = {}

    def hit(self, key: str, ttl_seconds: int) -> int:
        now = self._clock()
        count, expires = self._data.get(key, (0, 0.0))
        if expires <= now:
            count, expires = 0, now + ttl_seconds
        count += 1
        self._data[key] = (count, expires)
        return count


class FrappeCounters:
    """Counters in the shared cache (Redis), namespaced by site; atomic increment."""

    def hit(self, key: str, ttl_seconds: int) -> int:
        import frappe

        full = f"{frappe.local.site}|{key}"
        try:
            count = frappe.cache.incrby(full, 1)
            if count == 1:
                frappe.cache.expire(full, ttl_seconds)
            return int(count)
        except Exception:  # noqa: BLE001 - if the cache is down, do not lock every visitor out: the IP limit still holds
            return 0


_backend: CounterBackend | None = None


def set_backend(backend: CounterBackend | None) -> None:
    global _backend
    _backend = backend


def _counters() -> CounterBackend:
    return _backend if _backend is not None else FrappeCounters()


# --------------------------------------------------------------------------- hashing


def hash_ip(ip: str, day: str) -> str:
    """HMAC of the address with a salt that changes every day, so it cannot be linked across days or reversed."""
    salt = _session.hkdf(_session._site_key(), b"ip-salt:" + str(day).encode(), salt=b"rsa-widget-ip-v1")
    return hmac.new(salt, (ip or "").strip().encode("utf-8"), hashlib.sha256).hexdigest()[:32]


# --------------------------------------------------------------------------- spam


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


def spam_score(text: str, recent: list[str], signals: dict) -> float:
    """0 (clean) to 1 (certain spam). Link count, repeated text, known phrases, cadence, a filled honeypot, typing speed.

    ``signals``: ``honeypot`` (str), ``typing_ms`` (int, time the visitor spent writing), ``seconds_since_last`` (float),
    ``messages_last_minute`` (int).
    """
    if str(signals.get("honeypot") or "").strip():
        return 1.0  # a person never sees the hidden field
    text = text or ""
    low = text.lower()
    score = 0.0
    links = len(LINK.findall(text))
    if links:
        score += min(0.2 + 0.2 * links, 0.6)
    if sum(1 for phrase in SPAM_PHRASES if phrase in low) >= 1:
        score += 0.5
    here = _norm(text)
    if here and recent:
        repeats = sum(1 for earlier in recent[-10:] if _norm(earlier) == here)
        if repeats:
            score += min(0.35 * repeats, 0.8)
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 12 and sum(1 for c in letters if c.isupper()) / len(letters) > 0.8:
        score += 0.15
    if re.search(r"(.)\1{9,}", text):
        score += 0.25
    typing_ms = signals.get("typing_ms")
    if isinstance(typing_ms, (int, float)) and len(text) >= 20 and typing_ms < MIN_TYPING_MS:
        score += 0.3
    since = signals.get("seconds_since_last")
    if isinstance(since, (int, float)) and since < 1.0:
        score += 0.25
    if int(signals.get("messages_last_minute") or 0) > 12:
        score += 0.3
    return round(min(score, 1.0), 3)


def spam_verdict(score: float) -> str:
    return "block" if score >= SPAM_BLOCK else "hide" if score >= SPAM_HIDE else "ok"


# --------------------------------------------------------------------------- rate limits


def allow_request(company: str, inbox: str, session_id: str | None, ip_hash: str, kind: str, now: datetime,
                  limits: dict | None = None) -> tuple[bool, int]:
    """(allowed, retry_after seconds). Counts the request against the IP, the session and the Company; any cap stops it.

    ``limits`` may override per-kind caps (the Widget Config values), never raise them above the defaults for the IP.
    """
    table = DEFAULT_LIMITS.get(kind)
    if table is None:
        return False, 60  # an unknown kind is refused, never unlimited
    window = int(table["window"])
    overrides = (limits or {}).get(kind) or {}
    caps = {scope: overrides.get(scope, table[scope]) for scope in ("ip", "session", "company")}
    if overrides.get("ip") is not None:
        caps["ip"] = min(int(overrides["ip"]), table["ip"])
    bucket = int(_aware(now).timestamp()) // window
    retry_after = window - (int(_aware(now).timestamp()) % window)
    scopes = [("ip", ip_hash), ("company", f"{company}|{inbox}")]
    if session_id:
        scopes.append(("session", session_id))
    counters = _counters()
    ok = True
    for scope, ident in scopes:
        cap = caps.get(scope)
        if cap is None:
            continue
        if counters.hit(f"rsa_w:{kind}:{scope}:{ident}:{bucket}", window + 5) > int(cap):
            ok = False  # keep counting the other scopes: a flood stays visible in every counter
    return (True, 0) if ok else (False, int(retry_after))


def limits_from_config(config: dict) -> dict:
    """The per-Company caps a Widget Config sets (new sessions and messages per hour), in ``allow_request`` shape."""
    out: dict = {}
    sessions = int(config.get("max_new_sessions_per_hour") or 0)
    messages = int(config.get("max_messages_per_session_per_hour") or 0)
    if sessions > 0:
        out["open"] = {"company": sessions}
    if messages > 0:
        out["send"] = {"session": messages}
    return out


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# --------------------------------------------------------------------------- cron


def purge_old_sessions(now: datetime | None = None) -> int:
    """Daily: drop sessions past their retention and blank old IP hashes. Messages stay with their conversation."""
    import frappe
    from frappe.utils import now_datetime

    current = now or now_datetime()
    cutoff = current - timedelta(days=SESSION_RETENTION_DAYS)
    ip_cutoff = current - timedelta(days=IP_HASH_RETENTION_DAYS)
    table = frappe.qb.DocType("Conv Visitor Session")
    frappe.qb.update(table).set(table.ip_hash, None).where(table.created_at < ip_cutoff).run()
    names = frappe.get_all("Conv Visitor Session", filters={"created_at": ["<", cutoff]}, pluck="name", limit=2000)
    for name in names:
        if frappe.db.exists("Sales Conversation", {"visitor_session": name}):
            continue  # a conversation still points at it: the retention job removes both together
        frappe.delete_doc("Conv Visitor Session", name, ignore_permissions=True, force=True)
    return len(names)
