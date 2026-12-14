"""Telegram channel: a documented stub (decision D8). Every operation that would talk to Telegram raises
``ChannelNotAvailable``; the settings page lists the channel as "coming soon". Setup notes for the later build are in
``docs/conversation-agent/channels-telegram.md``. Owner: CA3.
"""

from __future__ import annotations

from datetime import datetime, timezone

from reckon_sales_agent.conversations.errors import ChannelNotAvailable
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

COMING_SOON = "Telegram is coming soon. It is not available yet."


class TelegramAdapter:
    channel_type: ChannelType = "Telegram"
    capabilities = ChannelCapabilities(attachments=False, reply_window_hours=None, templates=False, typing=False,
                                       read_receipts=False)

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        raise ChannelNotAvailable(COMING_SOON)

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        raise ChannelNotAvailable(COMING_SOON)

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        raise ChannelNotAvailable(COMING_SOON)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        return ChannelHealth(False, COMING_SOON, datetime.now(timezone.utc))

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        raise ChannelNotAvailable(COMING_SOON)
