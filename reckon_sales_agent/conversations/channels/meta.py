"""Messenger and Instagram adapter: wraps the existing Meta webhook parsing and Send API (design 8.1). Owner: CA3.

Inbound parsing and the signature check reuse ``agents.chat`` (the same functions the live webhook uses today), so the
endpoints and signatures do not change. Outbound goes through ``providers.channels.meta_send`` (the one place that calls
the Graph API). The 24-hour reply window is kept; outside it the adapter says plainly what to do.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone

from reckon_sales_agent.conversations.channels.base import recipient_context, window_reply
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

MAX_BODY = 256 * 1024
_SIGNATURE = "x-hub-signature-256"


def _header(headers: dict, name: str) -> str | None:
    for key, value in (headers or {}).items():
        if str(key).lower() == name:
            return str(value)
    return None


def default_secret() -> str:
    """The Meta app secret from Platform Settings (never returned, never logged)."""
    from reckon_sales_agent.usage import platform_settings

    platform = platform_settings()
    return platform.get_password("meta_app_secret", raise_exception=False) if platform.get("meta_app_secret") else ""


def default_sender(company: str, social_account: str | None, channel: str, recipient: str, text: str) -> str:
    from reckon_sales_agent.providers.channels import ChannelUnavailable, meta_send

    try:
        return meta_send(company, social_account, channel, recipient, text)
    except ChannelUnavailable as exc:
        raise ChannelError(str(exc)) from None


class MetaAdapter:
    capabilities = ChannelCapabilities(attachments=False, reply_window_hours=24, templates=False, typing=False,
                                       read_receipts=False)

    def __init__(self, channel_type: ChannelType = "Messenger", secret_provider: Callable[[], str] | None = None,
                 sender: Callable[..., str] | None = None, context: Callable[..., dict] | None = None):
        if channel_type not in ("Messenger", "Instagram"):
            raise ChannelError("This is not a Meta channel.")
        self.channel_type = channel_type
        self._secret = secret_provider or default_secret
        self._sender = sender or default_sender
        self._context = context or recipient_context

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        from reckon_sales_agent.agents.chat import verify_meta_signature

        if len(request.body or b"") > MAX_BODY:
            return False
        return verify_meta_signature(self._secret(), request.body or b"", _header(request.headers, _SIGNATURE))

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        from reckon_sales_agent.agents.chat import meta_events

        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ChannelError("The message could not be read.") from None
        if not isinstance(payload, dict):
            raise ChannelError("The message could not be read.")
        account = inbox.settings.get("external_ref")
        out: list[InboundMessage] = []
        for event in meta_events(payload)[:100]:
            if event["channel"] != self.channel_type:
                continue
            if account and event["account_id"] != str(account):
                continue  # a message for another Page than this inbox's: not ours
            at = event.get("at") or request.received_at or datetime.now(timezone.utc)
            out.append(InboundMessage(
                channel=self.channel_type, inbox=inbox.name, external_id=f"meta:{event['external_id']}",
                thread_ref=event["contact_id"], sender_ref=event["contact_id"], sender_name=event.get("contact_name"),
                sender_email=None, sender_phone=None, text=event["text"], html=None, at=at, verified_identity=True,
                meta={"account_id": event["account_id"], **({"audio": event["audio"]} if event.get("audio") else {})}))
        return out

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        recipient = (getattr(message, "recipient_ref", None) or self._context(message).get("thread_ref") or "").strip()
        if not recipient:
            return SendResult(ok=False, external_id=None, retryable=False,
                              error="We do not know who to send this to. Ask the customer to write again.")
        try:
            external = self._sender(inbox.company, inbox.settings.get("social_account"), self.channel_type, recipient,
                                    message.text[:2000])
        except ChannelError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=True)
        return SendResult(ok=True, external_id=external, error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = datetime.now(timezone.utc)
        if not inbox.settings.get("social_account"):
            return ChannelHealth(False, f"Connect your {self.channel_type} account first (Integrations, Social accounts).", now)
        if not inbox.settings.get("enabled", 1):
            return ChannelHealth(False, "This inbox is switched off.", now)
        return ChannelHealth(True, f"{self.channel_type} is connected. Messages arrive through Meta's webhook.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return window_reply(conversation.last_inbound_at, now, 24, self.channel_type)
