"""Widget public configuration, embed snippet and allowed-origin validation. Owner: CA3 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    PublicWidgetConfig,
)


def widget_public_config(public_key: str) -> PublicWidgetConfig | None:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def embed_snippet(company: str, inbox: str, site_url: str) -> str:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def validate_origins(text: str) -> list[str]:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
