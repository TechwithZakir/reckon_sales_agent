"""Send decision for assistant output (facts only) and the sensitive-topic check. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    SendDecision,
    SendFacts,
)


def decide_send(facts: SendFacts) -> SendDecision:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def is_sensitive(text: str, blocked_topics: list[str], language: str) -> bool:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
