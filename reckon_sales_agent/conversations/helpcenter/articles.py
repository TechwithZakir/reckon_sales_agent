"""Help articles: save, publish, archive, Markdown render and slugs. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations


def save_article(company: str, actor: str, data: dict, name: str | None = None) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def publish(company: str, article: str, actor: str) -> None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def archive(company: str, article: str, actor: str) -> None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def render_markdown(md: str) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def slugify(title: str, taken: set[str]) -> str:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
