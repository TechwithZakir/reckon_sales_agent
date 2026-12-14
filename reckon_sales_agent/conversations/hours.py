"""Business hours: pure open/closed and minutes-between. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime

from reckon_sales_agent.conversations.types import (
    HoursSpec,
)


def is_open(hours: HoursSpec, at: datetime) -> bool:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def minutes_between(hours: HoursSpec | None, a: datetime, b: datetime) -> int:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
