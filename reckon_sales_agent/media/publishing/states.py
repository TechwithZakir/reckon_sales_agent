"""Publication states and pure rules (no Frappe). Design 15.5: draft, pending approval, approved, scheduled, sent or
published, failed, cancelled. ``publishing`` is the short in-flight state that makes a claim by one worker visible."""

from __future__ import annotations

import hashlib
import json

STATUSES = ("draft", "pending_approval", "approved", "scheduled", "publishing", "published", "failed", "cancelled")
ACTIVE = frozenset({"draft", "pending_approval", "approved", "scheduled", "publishing", "published"})   # block a duplicate
TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"pending_approval", "approved", "scheduled", "cancelled"}),
    "pending_approval": frozenset({"approved", "scheduled", "cancelled", "draft"}),
    "approved": frozenset({"scheduled", "publishing", "cancelled", "failed"}),
    "scheduled": frozenset({"publishing", "approved", "cancelled", "failed"}),
    "publishing": frozenset({"published", "failed", "scheduled"}),     # scheduled again only for a retryable error
    "failed": frozenset({"approved", "scheduled", "cancelled"}),       # a manager retries or reschedules
    "published": frozenset(),
    "cancelled": frozenset(),
}
CHANNELS = ("Facebook Page", "LinkedIn", "Instagram", "Fake (test only)")
FAKE_CHANNEL = "Fake (test only)"
MAX_ATTEMPTS = 3
RETRY_DELAYS = (300, 900)               # seconds before the 2nd and 3rd attempt
STALE_PUBLISHING_SECONDS = 20 * 60      # a worker that died after calling the channel: outcome unknown
DEFAULT_DAILY_LIMIT = 25                # per Company and channel; site config ``rsa_publish_daily_limit`` overrides
MAX_CAPTION = 5000


def can_move(current: str, new: str) -> bool:
    return new in TRANSITIONS.get(current, frozenset())


def fingerprint(company: str, asset: str, revision: int, channel: str, account: str, caption: str, link: str = "") -> str:
    """What the approver agreed to. A change to any part after approval means the approval no longer covers it."""
    body = json.dumps([company, asset, int(revision), channel, account, (caption or "").strip(), (link or "").strip()],
                      ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def idempotency_key(company: str, asset: str, revision: int, channel: str, account: str, caption: str,
                    link: str = "") -> str:
    """Same picture version, channel, account and text for the same Company is the same publication."""
    return "pub-" + fingerprint(company, asset, revision, channel, account, caption, link)[:40]


def retry_delay(attempts: int) -> int:
    return RETRY_DELAYS[min(max(attempts, 1), len(RETRY_DELAYS)) - 1]
