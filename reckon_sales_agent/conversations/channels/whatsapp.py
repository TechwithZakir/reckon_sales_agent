"""WhatsApp adapter: wraps the providers already wired today (WhatChimp, frappe_whatsapp) (design 8.1). Owner: CA3.

Inbound messages reach us through the ``frappe_whatsapp`` app's ``WhatsApp Message`` record (the existing hook), so
``parse_inbound`` reads a small JSON copy of that record built by ``inbound_from_doc``; the platform already verified
the sender. Outbound text uses ``providers.channels.send`` (WhatChimp or frappe_whatsapp) through a shim shaped like an
outreach message. The 24-hour window and "send a template" rule are kept.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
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
SIGNATURE_HEADER = "X-Hub-Signature-256"


def canonical_phone(raw) -> str:
    """The one spelling of a customer's number ("+8801700000000") used for the contact, the thread and the lookup, so the
    live hook (``campaigns.engine.handle_whatsapp``) and this adapter always file a message in the same Conversation."""
    from reckon_sales_agent.discovery.normalize import normalize_phone

    return normalize_phone(raw)


def external_id(message_id, record_name) -> str:
    """The idempotency id of a message: Meta's id when we have it, else the record name. Same format as the live hook."""
    return f"wa:{message_id or record_name}"[:140]


def is_customer_message(data: dict, own_numbers=()) -> bool:
    """True only for a message a customer wrote to us. Our own sends (type Outgoing), Meta's echoes of them (a record
    from our own number) and empty records never enter the inbox, so a reply can never come back as a new message."""
    if str(data.get("type") or "Incoming") != "Incoming":
        return False
    sender = canonical_phone(data.get("from"))
    if not sender or not str(data.get("message") or "").strip():
        return False
    mine = {canonical_phone(n) for n in own_numbers if n}
    return sender not in mine


WEBHOOK_PATH = "/api/method/frappe_whatsapp.utils.webhook.webhook"  # confirm on the bench before wiring (docs/.../channels-whatsapp.md)
UNSET, ACCEPT, REJECT = "unset", "accept", "reject"


def signature_decision(app_secret, raw_body: bytes, header) -> str:
    """What to do with a POST to the provider app's WhatsApp webhook (pure).

    ``unset``: no Meta app secret is stored, so the check cannot run: let it through (the caller logs a warning).
    ``accept``: a secret is stored and the signature matches the raw body.
    ``reject``: a secret is stored and the signature is missing or wrong: fail closed."""
    if not str(app_secret or ""):
        return UNSET
    return ACCEPT if verify_webhook_signature(app_secret, raw_body, header) else REJECT


def enforce_webhook_signature() -> None:
    """``before_request`` hook. Does nothing except for a POST to the WhatsApp webhook path; there it checks Meta's
    ``X-Hub-Signature-256`` on the raw body against Platform Settings ``meta_app_secret``. With no secret stored it logs a
    warning (no body, no secret) and lets the request through; with a secret, a missing or wrong signature raises 401.
    Never logs or returns the secret, the signature or the body."""
    import frappe

    request = getattr(frappe.local, "request", None)
    if request is None or request.method != "POST" or request.path.rstrip("/") != WEBHOOK_PATH:
        return
    from reckon_sales_agent.usage import platform_settings

    platform = platform_settings()
    secret = platform.get_password("meta_app_secret", raise_exception=False) if platform.get("meta_app_secret") else ""
    outcome = signature_decision(secret, request.get_data() or b"", request.headers.get(SIGNATURE_HEADER))
    if outcome == UNSET:
        frappe.log_error(title="WhatsApp webhook not verified",
                         message="No Meta app secret is saved in Sales Agent Platform Settings, so the WhatsApp webhook "
                                 "signature was not checked.")
    elif outcome == REJECT:
        frappe.log_error(title="WhatsApp webhook rejected", message="The signature does not match the Meta app secret.")
        raise frappe.AuthenticationError("invalid signature")


def resolve_company(account, companies_using_it) -> str | None:
    """The Company for a WhatsApp account, from the settings on the server (never from the message or the request).

    Exactly one Company may use an account. If none does, or two do, the message is not filed under anyone: guessing between
    two tenants would put one customer's chat in another Company's inbox."""
    found = sorted({c for c in companies_using_it if c})
    return found[0] if str(account or "").strip() and len(found) == 1 else None


def inbox_needed(account, existing_whatsapp_inboxes) -> bool:
    """Should the WhatsApp inbox be made now? Yes when the Company has chosen a WhatsApp account and has no WhatsApp inbox
    yet, so the connected number is visible in Chat and channels before the first customer writes."""
    return bool(str(account or "").strip()) and not list(existing_whatsapp_inboxes)


def verify_webhook_signature(app_secret, raw_body: bytes, header) -> bool:
    """Meta's ``X-Hub-Signature-256`` check on the RAW body, with the platform's Meta app secret. The provider app's
    own webhook cannot be shown to do this from here, so a hook in front of it must call this (see ca3-notes.md)."""
    from reckon_sales_agent.agents.chat import verify_meta_signature

    return verify_meta_signature(app_secret, raw_body, header)


def inbound_from_doc(doc, inbox: str) -> RawInbound:
    """A ``RawInbound`` from a ``WhatsApp Message`` record (type Incoming). Called by the lead's hook change."""
    body = json.dumps({"source": INTERNAL_SOURCE, "id": doc.name, "from": doc.get("from"), "message": doc.get("message"),
                       "profile_name": doc.get("profile_name") or doc.get("contact_name"),
                       "message_id": doc.get("message_id"), "account": doc.get("whatsapp_account"), "type": doc.get("type") or "Incoming",
                       "at": str(doc.get("creation") or "")}, ensure_ascii=False).encode("utf-8")
    return RawInbound(headers={}, body=body, received_at=datetime.now(timezone.utc))


@dataclass(frozen=True)
class TemplateOutbound(OutboundMessage):
    """An outbound message that is an approved template with its filled-in values (WhatsApp only)."""
    template_params: tuple[str, ...] = ()
    template_language: str = "en"


def default_send(company: str, recipient: str, text: str, template: str | None, params: tuple[str, ...] = (),
                 language: str = "en",
                 account: str | None = None) -> str | None:
    """Send with the Company's own connection when it has one (ES3), else through the shared provider account."""
    from reckon_sales_agent.conversations import wa_connection
    from reckon_sales_agent.conversations.wa_numbers import extra_account

    extra = extra_account(company, account)
    if extra:  # one of the Company's other numbers: only ever its own connection, never the main number
        return wa_connection.send(company, recipient, text, template, params, language, account=extra)
    if wa_connection.route_for(company).kind != wa_connection.SHARED:
        return wa_connection.send(company, recipient, text, template, params, language)
    return shared_send(company, recipient, text, template, params)


def shared_send(company: str, recipient: str, text: str, template: str | None, params: tuple[str, ...] = ()) -> str | None:
    from reckon_sales_agent.providers import channels as provider
    from reckon_sales_agent.usage import get_settings

    settings = get_settings(company)
    shim = SimpleNamespace(name=None, company=company, recipient=recipient, body=text, whatsapp_template=template,
                           whatsapp_params=",".join(params) if params else None, get=lambda key, default=None: getattr(shim, key, default))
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
        if not is_customer_message(data):
            return []  # an Outgoing record, an echo of our own number, or empty
        phone = canonical_phone(data.get("from"))
        text = str(data.get("message") or "").strip()[:4000]
        if not data.get("message_id") and not data.get("id"):
            raise ChannelError("The message has no id.")
        external = external_id(data.get("message_id"), data.get("id"))
        return [InboundMessage(
            channel="WhatsApp", inbox=inbox.name, external_id=external, thread_ref=phone, sender_ref=phone,
            sender_name=(str(data.get("profile_name") or "").strip()[:80] or None), sender_email=None,
            sender_phone=phone, text=text, html=None, at=request.received_at or datetime.now(timezone.utc),
            verified_identity=True, meta={})]

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        recipient = (getattr(message, "recipient_ref", None) or self._context(message).get("thread_ref") or "").strip()
        if not recipient:
            return SendResult(ok=False, external_id=None, retryable=False, error="We do not have this customer's number.")
        try:
            params = tuple(getattr(message, "template_params", ()) or ())
            args = (inbox.company, recipient, message.text[:4000], message.template)
            language = getattr(message, "template_language", "en")
            extra = ((params,) if params or language != "en" else ()) + ((language,) if language != "en" else ())
            number = inbox.settings.get("whatsapp_account") or inbox.settings.get("external_ref")
            named = {"account": number} if number and self._sender is default_send else {}
            external = self._sender(*args, *extra, **named)
        except ChannelError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=False)
        return SendResult(ok=True, external_id=external, error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = datetime.now(timezone.utc)
        # The inbox made by the first message holds the account in ``external_ref``; one chosen by hand in ``whatsapp_account``.
        if not (inbox.settings.get("whatsapp_account") or inbox.settings.get("external_ref")):
            return ChannelHealth(False, "Choose the WhatsApp number for this inbox (Integrations, WhatsApp).", now)
        return ChannelHealth(True, "WhatsApp is connected. Replies are free text for 24 hours, then a template.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return window_reply(conversation.last_inbound_at, now, 24, "WhatsApp")
