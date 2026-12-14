"""Knowledge sources: chunking and indexing for the support assistant. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations


def index_source(company: str, source: str) -> int:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def chunk_text(text: str, heading: str | None, max_words: int = 200, overlap: int = 20) -> list[str]:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def remove_source(company: str, source: str) -> None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def on_article_published(company: str, article: str) -> None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
