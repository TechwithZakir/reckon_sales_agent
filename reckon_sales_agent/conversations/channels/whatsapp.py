"""WhatsApp adapter: wraps the providers already wired today (WhatChimp, frappe_whatsapp) (design 8.1). Owner: CA3.

Inbound messages reach us through the ``frappe_whatsapp`` app's ``WhatsApp Message`` record (the existing hook), so
``parse_inbound`` reads a small JSON copy of that record built by ``inbound_from_doc``; the platform already verified
the sender. Outbound text uses ``providers.channels.send`` (WhatChimp or frappe_whatsapp) through a shim shaped like an
outreach message. The 24-hour window and "send a template" rule are kept.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from types import SimpleNamespace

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

INTERNAL_SOURCE = "frappe_whatsapp"


def inbound_from_doc(doc, inbox: str) -> RawInbound:
    """A ``RawInbound`` from a ``WhatsApp Message`` record (type Incoming). Called by the lead's hook change."""
    body = json.dumps({"source": INTERNAL_SOURCE, "id": doc.name, "from": doc.get("from"), "message": doc.get("message"),
                       "profile_name": doc.get("profile_name") or doc.get("contact_name"),
                       "message_id": doc.get("message_id"), "account": doc.get("whatsapp_account"),
                       "at": str(doc.get("creation") or "")}, ensure_ascii=False).encode("utf-8")
    return RawInbound(headers={}, body=body, received_at=datetime.now(timezone.utc))


def default_send(company: str, recipient: str, text: str, template: str | None) -> str | None:
    from reckon_sales_agent.providers import channels as provider
    from reckon_sales_agent.usage import get_settings

    settings = get_settings(company)
    shim = SimpleNamespace(name="conv", company=company, recipient=recipient, body=text, whatsapp_template=template,
                           whatsapp_params=None, get=lambda key, default=None: getattr(shim, key, default))
    try:
        result = provider._whatsapp(shim, settings)
    except provider.ChannelUnavailable as exc:
        raise ChannelError(str(exc)) from None
    return result.provider_message_id


class WhatsAppAdapter:
    channel_type: ChannelType = "WhatsApp"
    capabilities = ChannelCapabilities(attachments=False, reply_window_hours=24, templates=True, typing=False,
                                       read_receipts=True)

    def __init__(self, sender: Callable[[str, str, str, str | None], str | None] | None = None,
                 context: Callable[..., dict] | None = None):
        self._sender = sender or default_send
        self._context = context or recipient_context

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        """True only for our own hook's copy of a stored WhatsApp Message (the provider app already checked the sender)."""
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        return isinstance(data, dict) and data.get("source") == INTERNAL_SOURCE

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        if not self.verify_inbound(request, inbox):
            raise ChannelError("The message could not be read.")
        data = json.loads(request.body.decode("utf-8"))
        phone = "".join(c for c in str(data.get("from") or "") if c.isdigit())
        text = str(data.get("message") or "").strip()[:4000]
        if not phone or not text:
            return []
        external = str(data.get("message_id") or data.get("id") or "")[:120]
        if not external:
            raise ChannelError("The message has no id.")
        return [InboundMessage(
            channel="WhatsApp", inbox=inbox.name, external_id=f"whatsapp:{external}", thread_ref=phone, sender_ref=phone,
            sender_name=(str(data.get("profile_name") or "").strip()[:80] or None), sender_email=None,
            sender_phone="+" + phone, text=text, html=None, at=request.received_at or datetime.now(timezone.utc),
            verified_identity=True, meta={})]

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        recipient = (getattr(message, "recipient_ref", None) or self._context(message).get("thread_ref") or "").strip()
        if not recipient:
            return SendResult(ok=False, external_id=None, retryable=False, error="We do not have this customer's number.")
        try:
            external = self._sender(inbox.company, recipient, message.text[:4000], message.template)
        except ChannelError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=False)
        return SendResult(ok=True, external_id=external, error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = datetime.now(timezone.utc)
        if not inbox.settings.get("whatsapp_account"):
            return ChannelHealth(False, "Choose the WhatsApp number for this inbox (Integrations, WhatsApp).", now)
        return ChannelHealth(True, "WhatsApp is connected. Replies are free text for 24 hours, then a template.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return window_reply(conversation.last_inbound_at, now, 24, "WhatsApp")
