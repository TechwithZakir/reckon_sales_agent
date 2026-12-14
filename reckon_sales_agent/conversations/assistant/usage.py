"""Support AI usage: reserve, answer audit rows, auto-resolve cron, worker entry. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime


def reserve_ai(company: str, conversation: str | None, reference=None) -> None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def record_answer(company: str, **fields) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def auto_resolve_due(now: datetime | None = None) -> int:
    """Scheduler entry: returns at once until CA4 implements it."""
    return 0


def run_for_message(company: str, conversation: str, message: str) -> None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
