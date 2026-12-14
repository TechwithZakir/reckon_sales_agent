"""Retrieval for the support assistant: Company-scoped lexical ranking. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    Passage,
)


def search(company: str, query: str, language: str, k: int = 6) -> list[Passage]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def rank(query_tokens: list[str], chunks: list[dict], k: int) -> list[tuple[dict, float]]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
