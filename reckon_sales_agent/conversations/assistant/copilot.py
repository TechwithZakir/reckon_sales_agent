"""Copilot for agents: suggest, summarise, rewrite, translate, label. Never auto-sent. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from typing import Literal

from reckon_sales_agent.conversations.types import (
    UserCtx,
)


def suggest_reply(company: str, ctx: UserCtx, conversation: str, instruction: str | None = None) -> dict:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def summarize(company: str, ctx: UserCtx, conversation: str) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def rewrite(company: str, ctx: UserCtx, text: str, tone: str) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def translate(company: str, ctx: UserCtx, text: str, to: Literal['en', 'bn']) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def suggest_labels(company: str, ctx: UserCtx, conversation: str) -> list[str]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
