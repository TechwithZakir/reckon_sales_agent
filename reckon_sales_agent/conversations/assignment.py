"""Pick an assignee (pure), agent availability and capacity. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from reckon_sales_agent.conversations.types import (
    AgentLoad,
)


def pick_assignee(candidates: list[AgentLoad], strategy: Literal['Round robin', 'Least busy'], last_assigned: str | None) -> str | None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def auto_assign(company: str, conversation: str) -> str | None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def set_my_status(company: str, user: str, status: Literal['Online', 'Busy', 'Offline']) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def mark_stale_offline(now: datetime | None = None) -> int:
    """Scheduler entry: returns at once until CA1 implements it."""
    return 0
