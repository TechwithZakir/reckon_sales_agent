"""Widget abuse controls: spam score, rate limits, IP hashing, old session purge. Owner: CA3 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime


def spam_score(text: str, recent: list[str], signals: dict) -> float:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def allow_request(company: str, inbox: str, session_id: str | None, ip_hash: str, kind: str, now: datetime) -> tuple[bool, int]:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def hash_ip(ip: str, day: str) -> str:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def purge_old_sessions(now: datetime | None = None) -> int:
    """Scheduler entry: returns at once until CA3 implements it."""
    return 0
