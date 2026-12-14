"""Help search: lexical scoring and Bangla-aware tokens. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    SearchHit,
)


def search(company: str, portal: str, locale: str, query: str, limit: int = 10) -> list[SearchHit]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def score(query_tokens: list[str], doc_tokens: dict[str, list[str]]) -> float:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def normalise(text: str) -> list[str]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def warm_cache() -> int:
    """Scheduler entry: returns at once until CA4 implements it."""
    return 0
