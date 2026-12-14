"""Help portals: host and path resolution, published article lookup. Owner: CA4 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    ArticlePublic,
    PortalRef,
)


def resolve_portal(host: str, path: str) -> PortalRef | None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def public_article(portal: str, locale: str, slug: str) -> ArticlePublic | None:
    """CA4 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
