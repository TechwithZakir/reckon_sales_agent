"""Who may see and do what: pure visibility core plus the Frappe permission hooks. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    ACTION_NAMES,
    ConversationFacts,
    ListFilter,
    UserCtx,
)

ACTIONS = ACTION_NAMES


def user_ctx(user: str | None = None) -> UserCtx:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def can_view(ctx: UserCtx, facts: ConversationFacts) -> bool:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def can(ctx: UserCtx, action: str, facts: ConversationFacts | None = None) -> bool:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def list_filter(ctx: UserCtx) -> ListFilter:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def assert_can(ctx: UserCtx, action: str, conversation: str | None = None) -> None:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
