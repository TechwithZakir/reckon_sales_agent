"""Plain-language failures for social channels (pure).

A provider's error body is read only for short error codes; the text a person sees is ours, so a raw body, a token or a
signed URL can never reach a screen, a log or a task.
"""

from __future__ import annotations

import re
import time


class SocialError(Exception):
    """A platform refused or could not be reached; ``manual`` means a person must post it instead."""

    def __init__(self, message: str, manual: bool = False):
        super().__init__(message)
        self.manual = manual


class ChannelError(SocialError):
    """A classified failure. ``kind`` is one of ``KINDS``; ``retry_after`` is seconds, when waiting helps."""

    def __init__(self, message: str, *, kind: str = "rejected", retry_after: int | None = None,
                 manual: bool = False, reconnect: bool = False, vendor_code: str = ""):
        super().__init__(message, manual=manual)
        self.kind, self.retry_after, self.reconnect, self.vendor_code = kind, retry_after, reconnect, vendor_code


KINDS = ("reconnect", "permission", "review", "paid", "rate", "quota", "blocked", "content", "unavailable", "rejected")

_MESSAGES = {
    "reconnect": "{p} no longer lets us in. Reconnect {p} on the Channels page.",
    "permission": "{p} did not give this app the permission it needs. Reconnect {p} and accept every permission it asks for.",
    "review": "{p} has not approved Reckon's app for this yet (app review). Please post it by hand for now.",
    "paid": "{p} only allows this on a paid plan of its developer access. Please post it by hand for now.",
    "rate": "{p} asked us to slow down. We will try again later.",
    "quota": "The daily limit for {p} is used up. We will try again after it resets.",
    "blocked": "{p} has temporarily blocked posting from this account. Check the account on {p} itself.",
    "content": "{p} did not accept this post. Check the text, link and picture against {p}'s rules.",
    "unavailable": "{p} could not be reached or had a problem. We will try again.",
    "rejected": "{p} did not accept the request.",
}
_RETRY_DEFAULT = {"rate": 900, "quota": 6 * 3600, "unavailable": 300}
_CODE = re.compile(r"[^A-Za-z0-9_.:-]")


def clean_code(value) -> str:
    return _CODE.sub("", str(value if value is not None else ""))[:40]


_URL = re.compile(r"https?://\S+")


def scrub_message(text: str, *secrets, limit: int = 300) -> str:
    """A message safe to store or show: links and any known secret removed, one line, shortened."""
    out = str(text or "")
    for secret in secrets:
        if secret and len(str(secret)) >= 6:
            out = out.replace(str(secret), "[hidden]")
    return " ".join(_URL.sub("[link]", out).split())[:limit]


def failure(platform: str, kind: str, *, retry_after: int | None = None, vendor_code: str = "") -> ChannelError:
    kind = kind if kind in KINDS else "rejected"
    if retry_after is None:
        retry_after = _RETRY_DEFAULT.get(kind)
    return ChannelError(_MESSAGES[kind].format(p=platform), kind=kind, retry_after=retry_after,
                        manual=kind in ("review", "paid", "permission"), reconnect=kind == "reconnect",
                        vendor_code=clean_code(vendor_code))


def retry_after_seconds(headers: dict | None, now: float | None = None) -> int | None:
    """From ``Retry-After`` (seconds) or X's ``x-rate-limit-reset`` (epoch seconds); capped at a day."""
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    now = time.time() if now is None else now
    try:
        if h.get("retry-after") not in (None, ""):
            return max(1, min(int(float(h["retry-after"])), 86400))
        if h.get("x-rate-limit-reset") not in (None, ""):
            return max(1, min(int(float(h["x-rate-limit-reset"]) - now), 86400))
    except (TypeError, ValueError):
        return None
    return None


def _g(body, *path):
    for key in path:
        body = body.get(key) if isinstance(body, dict) else None
    return body


def map_failure(platform: str, family: str, status: int, body, headers: dict | None = None) -> ChannelError:
    """``family``: meta, linkedin, google, tiktok, x."""
    after = retry_after_seconds(headers)
    kind, code = _classify(family, status, body)
    return failure(platform, kind, retry_after=after, vendor_code=code)


def _classify(family: str, status: int, body) -> tuple[str, str]:
    if family == "meta":
        code, sub = _g(body, "error", "code"), _g(body, "error", "error_subcode")
        c = int(code) if str(code).isdigit() else 0
        s = int(sub) if str(sub).isdigit() else 0
        if s == 2207042:
            return "quota", f"{c}/{s}"
        if s == 2207051 or c == 368:
            return "blocked", f"{c}/{s}"
        if s == 2207027:
            return "unavailable", f"{c}/{s}"
        if c == 190 or status == 401:
            return "reconnect", f"{c}/{s}"
        if c in (4, 17, 32, 341, 613) or 80000 <= c <= 80099:
            return "rate", f"{c}/{s}"
        if c in (3, 10) or 200 <= c <= 299:
            return "permission", f"{c}/{s}"
        if c in (100, 120, 324) or 2207000 <= s <= 2207099 or status in (400, 422):
            return "content", f"{c}/{s}"
        return ("unavailable" if status >= 500 or c in (1, 2) else "rejected"), f"{c}/{s}"
    if family == "linkedin":
        code = str(_g(body, "code") or _g(body, "serviceErrorCode") or "")
        if status == 401:
            return "reconnect", code or "401"
        if status == 403:
            return "review", code or "403"
        if status == 429:
            return "rate", code or "429"
        if status in (400, 404, 409, 422):
            return "content", code or str(status)
        return ("unavailable" if status >= 500 else "rejected"), code or str(status)
    if family == "google":
        errors = _g(body, "error", "errors")
        reason = str(errors[0].get("reason") or "") if isinstance(errors, list) and errors and isinstance(errors[0], dict) else ""
        err = str(_g(body, "error") if isinstance(_g(body, "error"), str) else _g(body, "error", "status") or "")
        code = reason or err
        if status == 401 or err == "invalid_grant" or reason == "authError":
            return "reconnect", code or "401"
        if reason in ("quotaExceeded", "dailyLimitExceeded", "uploadLimitExceeded"):
            return "quota", code
        if reason in ("rateLimitExceeded", "userRateLimitExceeded") or status == 429:
            return "rate", code or "429"
        if reason in ("accessNotConfigured", "youtubeSignupRequired") or err == "PERMISSION_DENIED":
            return "review", code
        if status == 403:
            return "permission", code or "403"
        if status in (400, 404):
            return "content", code or str(status)
        return ("unavailable" if status >= 500 else "rejected"), code or str(status)
    if family == "tiktok":
        code = str(_g(body, "error", "code") or "")
        if code in ("access_token_invalid", "access_token_expired") or status == 401:
            return "reconnect", code or "401"
        if code in ("scope_not_authorized", "scope_permission_missed"):
            return "permission", code
        if code in ("unaudited_client_can_only_post_to_private_accounts", "url_ownership_unverified",
                    "app_not_approved"):
            return "review", code
        if code in ("rate_limit_exceeded",) or status == 429:
            return "rate", code or "429"
        if code in ("spam_risk_too_many_posts", "daily_post_limit_exceeded"):
            return "quota", code
        if code in ("spam_risk_user_banned_from_posting", "spam_risk"):
            return "blocked", code
        if code.startswith("invalid") or status == 400:
            return "content", code or "400"
        return ("unavailable" if status >= 500 else "rejected"), code or str(status)
    if family == "x":
        if status == 401:
            return "reconnect", "401"
        if status == 402 or str(_g(body, "title") or "") in ("CreditsDepleted", "UsageCapExceeded"):
            return "paid", str(_g(body, "title") or "402")
        if status == 403:
            return "paid", "403"
        if status == 429:
            return "rate", "429"
        if status in (400, 422):
            return "content", str(status)
        return ("unavailable" if status >= 500 else "rejected"), str(status)
    return "rejected", str(status)
