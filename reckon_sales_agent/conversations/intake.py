"""The only way a customer message enters a conversation (dedupe, contact, conversation, store). Owner: CA1 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from reckon_sales_agent.conversations.types import (
    InboundMessage,
    ReceiveResult,
)


def receive_message(company: str, inbound: InboundMessage) -> ReceiveResult:
    """CA1 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
