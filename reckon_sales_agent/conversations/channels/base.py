"""The channel adapter interface and the adapter registry. Owner: CA3 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from reckon_sales_agent.conversations.types import (
    ChannelCapabilities,
    ChannelHealth,
    ChannelType,
    ConversationRef,
    InboundMessage,
    InboxRef,
    OutboundMessage,
    RawInbound,
    ReplyWindow,
    SendResult,
)


class ChannelAdapter(Protocol):
    channel_type: ChannelType
    capabilities: ChannelCapabilities

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool: ...
    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]: ...
    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult: ...
    def health(self, inbox: InboxRef) -> ChannelHealth: ...
    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow: ...


def get_adapter(channel_type: ChannelType) -> ChannelAdapter:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError


def register_adapter(adapter: ChannelAdapter) -> None:
    """CA3 to implement. See docs/conversation-agent/contracts.md."""
    raise NotImplementedError
