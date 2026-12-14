"""Open, find and change conversations: status, priority, assignment, labels, read state, privacy. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from reckon_sales_agent.conversations.types import (
    ChannelType,
    ConversationFilters,
    ConversationRow,
    Priority,
    Status,
    UserCtx,
)


def get(company: str, conversation: str) -> Any:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def list_rows(company: str, ctx: UserCtx, filters: ConversationFilters, tab: Literal['mine', 'unassigned', 'all'], cursor: str | None, limit: int = 30) -> tuple[list[ConversationRow], str | None, dict[str, int]]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def open_or_create(company: str, inbox: str, contact: str, thread_ref: str, channel: ChannelType, now: datetime) -> tuple[str, bool]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def set_status(company: str, conversation: str, status: Status, actor: str, until: datetime | None = None) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def set_priority(company: str, conversation: str, priority: Priority, actor: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def assign(company: str, conversation: str, actor: str, user: str | None, team: str | None = None) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def add_label(company: str, conversation: str, label: str, actor: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def remove_label(company: str, conversation: str, label: str, actor: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def mark_read(company: str, conversation: str, user: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def wake_snoozed(now: datetime | None = None) -> int:
    """Scheduler entry: returns at once until CA1 implements it."""
    return 0


def validate_filters(raw: dict) -> ConversationFilters:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def counts(company: str, ctx: UserCtx) -> dict[str, int]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def delete(company: str, conversation: str, actor: str) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def erase_contact(company: str, prospect: str, actor: str) -> dict:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def export_contact(company: str, prospect: str, actor: str) -> dict:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
