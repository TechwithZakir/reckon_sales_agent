"""Canned responses: whitelisted variable rendering and search. Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    UserCtx,
)


def render_template(text: str, variables: dict[str, str]) -> str:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def search_canned(company: str, ctx: UserCtx, query: str, inbox: str | None) -> list[dict]:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
