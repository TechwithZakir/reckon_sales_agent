"""SLA clocks: pure deadlines and state, plus the cron that marks At risk and Breached. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime

from reckon_sales_agent.conversations.types import (
    Deadlines,
    HoursSpec,
    SlaSpec,
    SlaState,
)


def compute_deadlines(policy: SlaSpec, start: datetime, hours: HoursSpec | None) -> Deadlines:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def sla_state(deadlines: Deadlines, now: datetime, first_reply_at: datetime | None, resolved_at: datetime | None, at_risk_percent: int = 80, start: datetime | None = None) -> SlaState:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def check_sla(now: datetime | None = None) -> int:
    """Scheduler entry: returns at once until CA1 implements it."""
    return 0
