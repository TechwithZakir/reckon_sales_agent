"""Widget visitor tokens and origin rules. Owner: CA3 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime

from reckon_sales_agent.conversations.types import (
    VisitorClaims,
)


def issue_token(inbox: str, session_id: str, now: datetime) -> str:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def verify_token(token: str, now: datetime) -> VisitorClaims:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def revoke_session(company: str, session_id: str) -> None:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def origin_allowed(origin: str | None, allowed: str | None) -> bool:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def frame_ancestors(allowed: str | None) -> str:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
