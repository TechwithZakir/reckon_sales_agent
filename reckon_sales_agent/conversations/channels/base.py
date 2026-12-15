"""The channel adapter interface, the adapter registry and the shared delivery rules (design 8.1). Owner: CA3.

Adapters translate between a channel and our typed model: they take and return dataclasses and never touch the
database for messages (``intake`` writes). Provider SDK calls stay in ``providers/``. Errors become plain
``ChannelError`` text without tokens. Retries are idempotent on ``external_id``.

Pure Python at import time: Frappe is imported only inside the few functions that read the site.
"""

from __future__ import annotations

import importlib
from datetime import datetime
from typing import Protocol

from reckon_sales_agent.conversations.errors import ChannelError, ChannelNotAvailable
from reckon_sales_agent.conversations.types import (
    AttachmentRef,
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

MAX_INBOUND_BYTES = 256 * 1024
# Delay in seconds before the next try, by attempt number; None = stop and show "Failed" with the plain reason.
RETRY_DELAYS = (60, 300, 1800, 7200, 21600)
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1


class ChannelAdapter(Protocol):
    channel_type: ChannelType
    capabilities: ChannelCapabilities

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool: ...
    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]: ...
    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult: ...
    def health(self, inbox: InboxRef) -> ChannelHealth: ...
    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow: ...


_REGISTRY: dict[str, ChannelAdapter] = {}
_DEFAULTS = (  # (module, class name, channel types it serves)
    ("web", "WebAdapter", ("Website",)),
    ("email", "EmailAdapter", ("Email",)),
    ("whatsapp", "WhatsAppAdapter", ("WhatsApp",)),
    ("meta", "MetaAdapter", ("Messenger", "Instagram")),
    ("telegram", "TelegramAdapter", ("Telegram",)),
    ("api", "ApiAdapter", ("API",)),
)


def register_adapter(adapter: ChannelAdapter) -> None:
    """Add or replace the adapter for its ``channel_type`` (tests register fakes; the defaults load on first use)."""
    channel_type = getattr(adapter, "channel_type", None)
    if not channel_type or not hasattr(adapter, "send") or not hasattr(adapter, "parse_inbound"):
        raise ChannelError("This is not a channel adapter.")
    _REGISTRY[channel_type] = adapter


def get_adapter(channel_type: ChannelType) -> ChannelAdapter:
    """The adapter for a channel type. Unknown types raise ``ChannelError`` (plain)."""
    if channel_type not in _REGISTRY:
        _load_defaults()
    try:
        return _REGISTRY[channel_type]
    except KeyError:
        raise ChannelError("This channel is not set up.") from None


def _load_defaults() -> None:
    for module, cls, types in _DEFAULTS:
        if all(t in _REGISTRY for t in types):
            continue
        adapter_cls = getattr(importlib.import_module(f"reckon_sales_agent.conversations.channels.{module}"), cls)
        for channel_type in types:
            _REGISTRY.setdefault(channel_type, adapter_cls(channel_type) if len(types) > 1 else adapter_cls())


def reset_registry() -> None:
    """For tests: forget every registered adapter so the defaults load again."""
    _REGISTRY.clear()


# --------------------------------------------------------------------------- delivery rules (used by messages.deliver)


def retry_delay(attempt: int) -> int | None:
    """Seconds to wait after failed attempt number ``attempt`` (1 = the first try), or None when to give up."""
    if attempt < 1 or attempt > len(RETRY_DELAYS):
        return None
    return RETRY_DELAYS[attempt - 1]


def idempotency_key(message: str) -> str:
    """One key per stored message: a retry or a double click sends the same key, so a channel can drop the repeat."""
    return f"out:{message}"[:140]


def send_through(adapter: ChannelAdapter, inbox: InboxRef, message: OutboundMessage) -> SendResult:
    """Call an adapter and turn every failure into a ``SendResult`` with a plain reason (never a traceback, never a token)."""
    try:
        result = adapter.send(inbox, message)
    except ChannelNotAvailable as exc:
        return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=False)
    except ChannelError as exc:
        return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=True)
    except Exception:  # noqa: BLE001 - a provider bug must not escape as a raw error with details
        return SendResult(ok=False, external_id=None, error="The message could not be sent. We will try again.",
                          retryable=True)
    if not isinstance(result, SendResult):
        return SendResult(ok=False, external_id=None, error="The channel gave an answer we could not read.",
                          retryable=False)
    return result


def classify_http(status: int) -> tuple[bool, bool]:
    """(ok, retryable) for an HTTP status from a provider: 2xx ok; 408, 425, 429 and 5xx retry; other 4xx are final."""
    if 200 <= status < 300:
        return True, False
    return False, status in (408, 425, 429) or status >= 500


def window_reply(last_inbound_at: datetime | None, now: datetime, hours: int | None, channel_name: str) -> ReplyWindow:
    """The reply-window rule shared by WhatsApp and Meta channels (24 hours), with plain guidance."""
    if hours is None or last_inbound_at is None:
        return ReplyWindow(open=True, reason=None, needs_template=False)
    a = last_inbound_at.replace(tzinfo=None) if last_inbound_at.tzinfo else last_inbound_at
    b = now.replace(tzinfo=None) if now.tzinfo else now
    if (b - a).total_seconds() <= hours * 3600:
        return ReplyWindow(open=True, reason=None, needs_template=False)
    return ReplyWindow(open=False, needs_template=True,
                       reason=f"More than {hours} hours since the customer wrote on {channel_name}. "
                              "Send an approved template message instead.")


# --------------------------------------------------------------------------- inbox and Drive access (read the site)


def load_inbox_ref(company: str, inbox: str) -> InboxRef:
    """An ``InboxRef`` for a Conv Inbox of this Company. Settings hold only non-secret values; secrets are read by the adapter."""
    import frappe

    row = frappe.db.get_value("Conv Inbox", inbox, ["name", "company", "channel_type", "enabled", "social_account",
                                                    "email_account", "whatsapp_account", "external_ref", "allow_attachments",
                                                    "title"], as_dict=True)
    if not row or row.company != company:
        raise ChannelError("This inbox was not found.")  # same answer for a missing inbox and another Company's
    settings = {k: row.get(k) for k in ("social_account", "email_account", "whatsapp_account", "external_ref",
                                        "allow_attachments", "title", "enabled")}
    if row.channel_type == "API":
        from frappe.utils.password import get_decrypted_password

        settings["api_key_hash"] = get_decrypted_password("Conv Inbox", inbox, "api_key_hash", raise_exception=False) or ""
    if row.channel_type == "Telegram":
        from frappe.utils.password import get_decrypted_password

        settings["telegram_secret"] = get_decrypted_password("Conv Inbox", inbox, "telegram_secret", raise_exception=False) or ""
    if row.channel_type == "Website":
        origins = frappe.db.get_value("Conv Widget Config", {"company": company, "inbox": inbox}, "allowed_origins")
        settings["allowed_origins"] = origins or ""
    return InboxRef(company=row.company, name=row.name, channel_type=row.channel_type, settings=settings)


def drive_upload(company: str, name: str, mime: str, data: bytes) -> AttachmentRef:
    """Store customer media in the Company's Drive (the only place customer media may live). Never a Frappe File."""
    fn = None
    # The Drive module's own function wins when it has one; ``storage.conversation_files`` is the fallback.
    for module in ("reckon_sales_agent.storage.service", "reckon_sales_agent.storage.conversation_files"):
        try:
            fn = getattr(importlib.import_module(module), "upload_inbound_attachment", None)
        except ImportError:  # pragma: no cover
            fn = None
        if callable(fn):
            break
    if not callable(fn):
        raise ChannelError("Google Drive is not connected for this company, so files cannot be received yet.")
    return fn(company, name, mime, data)


def recipient_context(message: OutboundMessage) -> dict:
    """Who a stored reply is for: ``thread_ref`` (platform id, wa_id, email root), ``email``, ``phone`` of the contact.

    ``OutboundMessage`` does not carry the recipient (contract gap, reported to the lead), so an adapter asks here. The
    conversation is read by name; the adapter's caller already checked it belongs to the Company.
    """
    import frappe

    row = frappe.db.get_value("Sales Conversation", message.conversation, ["company", "source_channel_ref", "prospect"],
                              as_dict=True)
    if not row:
        raise ChannelError("The conversation was not found.")
    contact = frappe.db.get_value("Sales Prospect", row.prospect, ["email", "phone"], as_dict=True) or {}
    return {"company": row.company, "thread_ref": row.source_channel_ref or "", "email": contact.get("email"),
            "phone": contact.get("phone")}
