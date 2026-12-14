"""Hourly and daily limits per token and per Company, and the abnormal-burst check (pure; counters are injected).

Fixed windows (the clock hour and the UTC day). Every call counts as a ``request``; ``resolve`` and ``capture`` also count
against their own, tighter, limits. A burst (far more than a person can click in one minute) revokes the token.
"""

from __future__ import annotations

from .errors import CaptureError

DEFAULT_LIMITS = {
    "token": {"request": (600, 3000), "resolve": (120, 600), "capture": (60, 500)},
    "company": {"request": (3000, 15000), "resolve": (600, 3000), "capture": (300, 2000)},
}
BURST_REQUESTS_PER_MINUTE = 120
BURST_CAPTURES_PER_MINUTE = 20
HOUR, DAY, MINUTE = 3600, 86400, 60


class Burst(Exception):
    """One token made far more calls in a minute than a person can: the caller revokes it."""


class MemoryCounters:
    """In-process counters with a clock (tests, and a fallback when the cache is down)."""

    def __init__(self, clock):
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

    def get(self, key: str) -> int:
        count, expires = self._data.get(key, (0, 0.0))
        return count if expires > self._clock() else 0


class FrappeCounters:
    """Counters in the shared cache (Redis), namespaced by site; atomic increment."""

    def hit(self, key: str, ttl_seconds: int) -> int:
        import frappe

        full = f"{frappe.local.site}|{key}"
        try:
            count = int(frappe.cache.incrby(full, 1))
            if count == 1:
                frappe.cache.expire(full, ttl_seconds)
            return count
        except Exception:  # noqa: BLE001 - the plan quota and the token expiry still hold if the cache is down
            return 0

    def get(self, key: str) -> int:
        import frappe

        try:
            return int(frappe.cache.get(f"{frappe.local.site}|{key}") or 0)
        except Exception:  # noqa: BLE001
            return 0


def merged_limits(override) -> dict:
    """DEFAULT_LIMITS with site-config overrides (``{"token": {"capture": [30, 200]}}``); bad values are ignored."""
    out = {scope: dict(kinds) for scope, kinds in DEFAULT_LIMITS.items()}
    for scope, kinds in (override or {}).items() if isinstance(override, dict) else ():
        for kind, pair in (kinds or {}).items() if isinstance(kinds, dict) else ():
            if scope in out and kind in out[scope] and isinstance(pair, (list, tuple)) and len(pair) == 2:
                try:
                    hour, day = int(pair[0]), int(pair[1])
                except (TypeError, ValueError):
                    continue
                if hour > 0 and day > 0:
                    out[scope][kind] = (hour, day)
    return out


def _kinds(kind: str) -> list[str]:
    return ["request"] + ([kind] if kind in ("resolve", "capture") else [])


def _windows(ts: float):
    return (("h", HOUR, int(ts // HOUR), int(ts // HOUR + 1) * HOUR - ts),
            ("d", DAY, int(ts // DAY), int(ts // DAY + 1) * DAY - ts))


def enforce(counters, *, token_id: str, company: str, kind: str, ts: float, limits: dict | None = None) -> None:
    """Count this call and refuse it when a window is full. Raises ``Burst`` or a 429 ``CaptureError``."""
    limits = limits or DEFAULT_LIMITS
    minute = int(ts // MINUTE)
    if counters.hit(f"lc:{token_id}:m:request:{minute}", 2 * MINUTE) > BURST_REQUESTS_PER_MINUTE:
        raise Burst("requests")
    if kind == "capture" and counters.hit(f"lc:{token_id}:m:capture:{minute}", 2 * MINUTE) > BURST_CAPTURES_PER_MINUTE:
        raise Burst("captures")
    worst = 0
    for scope, ident in (("token", token_id), ("company", company)):
        for one in _kinds(kind):
            hour_limit, day_limit = limits[scope][one]
            for tag, span, bucket, left in _windows(ts):
                count = counters.hit(f"lc:{scope}:{ident}:{one}:{tag}:{bucket}", span + 60)
                if count > (hour_limit if tag == "h" else day_limit):
                    worst = max(worst, int(left) + 1)
    if worst:
        raise CaptureError(429, "rate_limited", "You are saving too fast. Please wait a little and try again.", worst)


def remaining(counters, token_id: str, ts: float, limits: dict | None = None) -> dict:
    """What this token may still do in the current hour and day (for ``me``)."""
    limits = limits or DEFAULT_LIMITS
    out = {}
    for one in ("capture", "resolve"):
        hour_limit, day_limit = limits["token"][one]
        (_, _, hb, _), (_, _, db, _) = _windows(ts)
        out[f"{one}_hour"] = max(hour_limit - counters.get(f"lc:token:{token_id}:{one}:h:{hb}"), 0)
        out[f"{one}_day"] = max(day_limit - counters.get(f"lc:token:{token_id}:{one}:d:{db}"), 0)
    return out
