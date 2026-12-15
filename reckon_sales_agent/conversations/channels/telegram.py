"""Telegram channel (design 8.1, decision D8). Owner: CA3.

A Company makes a bot with BotFather and pastes its token on Chat and channels. We keep the token encrypted, register a
webhook with a random secret, and Telegram sends that secret back in ``X-Telegram-Bot-Api-Secret-Token`` on every update.
Inbound is accepted only with the right secret (compared in constant time) and ends in ``intake.receive_message``.
Replies go out through ``providers.telegram`` (the one place that calls api.telegram.org).
There is no reply window. Text messages only in this version: other updates are ignored, not stored.
"""

from __future__ import annotations

import hmac
import json
from collections.abc import Callable
from datetime import datetime, timezone

from reckon_sales_agent.conversations.channels.base import recipient_context
from reckon_sales_agent.conversations.errors import ChannelError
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

TELEGRAM_AUTH_HEADER = "x-telegram-bot-api-secret-token"
MAX_BODY = 256 * 1024
MAX_TEXT = 4000
NOT_CONNECTED = "Connect your Telegram bot first: paste the token BotFather gave you."


def _header(headers: dict, name: str) -> str:
    for key, value in (headers or {}).items():
        if str(key).lower() == name:
            return str(value)
    return ""


def default_sender(inbox: InboxRef, chat_id: str, text: str) -> str:
    """Send one text through the Company's bot. Raises ``TelegramSendError`` with plain wording."""
    from frappe.utils.password import get_decrypted_password

    from reckon_sales_agent.providers import telegram as api

    token = get_decrypted_password("Conv Inbox", inbox.name, "telegram_token", raise_exception=False)
    if not token:
        raise TelegramSendError(NOT_CONNECTED, retryable=False)
    try:
        return api.send(token, chat_id, text)
    except api.TelegramUnavailable as exc:
        raise TelegramSendError(str(exc), retryable=bool(getattr(exc, "retryable", True)),
                                retry_after=int(getattr(exc, "retry_after", 0) or 0)) from None


class TelegramSendError(ChannelError):
    def __init__(self, message: str, retryable: bool = True, retry_after: int = 0):
        super().__init__(message)
        self.retryable, self.retry_after = retryable, retry_after


class TelegramAdapter:
    channel_type: ChannelType = "Telegram"
    capabilities = ChannelCapabilities(attachments=False, reply_window_hours=None, templates=False, typing=False,
                                       read_receipts=False)

    def __init__(self, sender: Callable[[InboxRef, str, str], str] | None = None, context: Callable[..., dict] | None = None):
        self._sender = sender or default_sender
        self._context = context or recipient_context

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        secret = str(inbox.settings.get("telegram_secret") or "")
        if not secret or len(request.body or b"") > MAX_BODY:
            return False
        return hmac.compare_digest(_header(request.headers, TELEGRAM_AUTH_HEADER).encode(), secret.encode())

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        try:
            update = json.loads((request.body or b"").decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ChannelError("The message could not be read.") from None
        if not isinstance(update, dict):
            raise ChannelError("The message could not be read.")
        message = update.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("text"), str) or not message["text"].strip():
            return []  # edits, joins, stickers, photos: ignored in this version
        chat, sender = message.get("chat") or {}, message.get("from") or {}
        if not isinstance(chat, dict) or chat.get("type") != "private" or not isinstance(chat.get("id"), int) \
                or isinstance(message.get("message_id"), bool) or not isinstance(message.get("message_id"), int):
            return []  # groups and channels are not support chats
        if sender.get("is_bot"):
            return []
        name = " ".join(str(x) for x in (sender.get("first_name"), sender.get("last_name")) if x)[:80] or None
        stamp = message.get("date")
        at = datetime.fromtimestamp(stamp, timezone.utc) if isinstance(stamp, int) and 0 < stamp < 4_102_444_800 \
            else request.received_at or datetime.now(timezone.utc)
        return [InboundMessage(
            channel="Telegram", inbox=inbox.name, external_id=f"telegram:{inbox.name}:{chat['id']}:{message['message_id']}",
            thread_ref=str(chat["id"]), sender_ref=str(chat["id"]), sender_name=name, sender_email=None, sender_phone=None,
            text=message["text"][:MAX_TEXT], html=None, at=at, verified_identity=True,
            meta={"username": str(sender.get("username") or "")[:40]} if sender.get("username") else {})]

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        chat_id = (getattr(message, "recipient_ref", None) or self._context(message).get("thread_ref") or "").strip()
        if not chat_id.lstrip("-").isdigit():
            return SendResult(ok=False, external_id=None, retryable=False,
                              error="We do not know who to send this to. Ask the customer to write again.")
        try:
            external = self._sender(inbox, chat_id, message.text[:MAX_TEXT])
        except TelegramSendError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=exc.retryable)
        except ChannelError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=True)
        return SendResult(ok=True, external_id=external, error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = datetime.now(timezone.utc)
        if not inbox.settings.get("telegram_secret"):
            return ChannelHealth(False, NOT_CONNECTED, now)
        if not inbox.settings.get("enabled", 1):
            return ChannelHealth(False, "This inbox is switched off.", now)
        return ChannelHealth(True, "Your Telegram bot is connected. Messages to it arrive in Conversations.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return ReplyWindow(open=True, reason=None, needs_template=False)
