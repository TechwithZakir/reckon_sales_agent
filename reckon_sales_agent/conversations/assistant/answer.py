"""Answer a customer message from the Company's sources; never sends. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    AssistantAnswer,
    CitationRef,
    Passage,
)


def answer(company: str, conversation: str, message: str, trace_id: str) -> AssistantAnswer:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def verify_answer(text: str, citations: list[CitationRef], passages: list[Passage], settings: dict) -> list[str]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def filter_links(text: str, allowed_hosts: set[str]) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
