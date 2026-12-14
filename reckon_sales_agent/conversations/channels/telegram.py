"""Telegram (stub: raises ChannelNotAvailable) channel adapter (implements channels.base.ChannelAdapter). Owner: CA3 (stub from Step 0: bodies raise NotImplementedError until the sprint fills them)."""

from __future__ import annotations

from datetime import datetime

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


class TelegramAdapter:
    channel_type: ChannelType = "Telegram"
    capabilities = ChannelCapabilities(attachments=False, reply_window_hours=None, templates=False, typing=False,
                                       read_receipts=False)

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        raise NotImplementedError

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        raise NotImplementedError

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        raise NotImplementedError

    def health(self, inbox: InboxRef) -> ChannelHealth:
        raise NotImplementedError

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        raise NotImplementedError
