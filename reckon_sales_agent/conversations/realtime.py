"""Realtime hints (ids only) to permitted users, and the polling fallback. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    ConvEvent,
    UserCtx,
)


def publish(company: str, event: ConvEvent) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def changes_since(company: str, ctx: UserCtx, since: str, limit: int = 200) -> tuple[list[ConvEvent], str]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
