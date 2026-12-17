"""Website widget channel adapter (implements channels.base.ChannelAdapter). Owner: CA3.

The visitor's browser talks to our own origin (the iframe), so there is nothing to push: ``send`` only confirms the
stored reply and the widget fetches it with its next poll. The adapter also owns the shape of a visitor's message
(``build_inbound``), so the widget service and the adapter contract tests share one parser.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from reckon_sales_agent.conversations.errors import ChannelError, InvalidToken
from reckon_sales_agent.conversations.i18n import Msg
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
from reckon_sales_agent.conversations.widget import session as _session

MAX_TEXT = 2000
CLIENT_ID = re.compile(r"[A-Za-z0-9_\-]{8,64}")
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[^@\s<>,;\"']{1,190}\.[^@\s<>,;\"']{2,24}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f‪-‮⁦-⁩]")  # includes bidi override characters


def clean_text(value) -> str:
    """Visitor text: a string, control and bidi-override characters removed, trimmed. Not HTML-escaped: it is stored raw
    and always shown with ``textContent``."""
    if not isinstance(value, str):
        return ""
    return _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()


def strip_url(url: str | None) -> str | None:
    """A page address without query string or fragment (design 8.2 privacy); None when it is not an http(s) address."""
    try:
        parts = urlsplit(str(url or "").strip()[:500])
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return f"{parts.scheme}://{parts.netloc}{parts.path}"[:300]


def visitor_details(prechat: dict | None) -> tuple[dict, str | None]:
    """(clean details, error) from the pre-chat form. Details are unverified; they never merge into an existing contact."""
    data = prechat if isinstance(prechat, dict) else {}
    name = " ".join(clean_text(data.get("name")).split())[:80]
    email = clean_text(data.get("email")).lower()[:254]
    phone = re.sub(r"[^\d+]", "", clean_text(data.get("phone")))[:20]
    if email and not EMAIL.fullmatch(email):
        return {}, "That email address does not look right."
    return {"name": name or None, "email": email or None, "phone": phone or None,
            "consent": bool(data.get("consent"))}, None


def build_inbound(inbox: str, session_id: str, client_id: str, text: str, at: datetime, details: dict | None = None,
                  page_url: str | None = None, locale: str | None = None, attachments: tuple[AttachmentRef, ...] = (),
                  consent_version: str | None = None) -> InboundMessage:
    """The typed form of one visitor message. ``external_id`` is unique per message (session plus the browser's id)."""
    if not CLIENT_ID.fullmatch(client_id or ""):
        raise ChannelError("The message could not be read.")
    details = details or {}
    meta: dict = {}
    page = strip_url(page_url)
    if page:
        meta["page_url"] = page
    if details.get("consent"):
        meta["consent_given"] = True
        if consent_version:
            meta["consent_text_version"] = consent_version[:40]
    return InboundMessage(
        channel="Website", inbox=inbox, external_id=f"web:{session_id}:{client_id}", thread_ref=session_id,
        sender_ref=session_id, sender_name=details.get("name"), sender_email=details.get("email"),
        sender_phone=details.get("phone"), text=text[:MAX_TEXT], html=None, at=at, attachments=attachments,
        language=locale if locale in ("en", "bn") else None, verified_identity=False, meta=meta)


class WebAdapter:
    channel_type: ChannelType = "Website"
    capabilities = ChannelCapabilities(attachments=True, reply_window_hours=None, templates=False, typing=True,
                                       read_receipts=True)

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        """The visitor token in the JSON body is good and belongs to this inbox (never a header, never a URL)."""
        try:
            token = json.loads(request.body.decode("utf-8")).get("token")
            claims = _session.verify_token(token, request.received_at or datetime.now(timezone.utc))
        except (InvalidToken, ValueError, AttributeError, UnicodeDecodeError):
            return False
        return claims.inbox == inbox.name

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        if len(request.body) > 64 * 1024:
            raise ChannelError("The message is too large.")
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ChannelError("The message could not be read.") from None
        if not isinstance(data, dict):
            raise ChannelError("The message could not be read.")
        claims = _session.verify_token(data.get("token"), request.received_at or datetime.now(timezone.utc))
        if claims.inbox != inbox.name:
            raise InvalidToken(_session.UNIFORM_MESSAGE)
        text = clean_text(data.get("text"))
        if not text:
            raise ChannelError("Write a message.")
        if len(text) > MAX_TEXT:
            raise ChannelError(Msg("Keep the message under {0} characters.", MAX_TEXT))
        details, error = visitor_details(data.get("prechat"))
        if error:
            raise ChannelError(error)
        return [build_inbound(inbox.name, claims.session_id, str(data.get("client_id") or ""), text,
                              request.received_at or datetime.now(timezone.utc), details, data.get("page_url"),
                              data.get("locale"))]

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        if not message.text and not message.attachments:
            return SendResult(ok=False, external_id=None, error="There is nothing to send.", retryable=False)
        return SendResult(ok=True, external_id=f"web:out:{message.message}"[:140], error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = datetime.now(timezone.utc)
        if not inbox.settings.get("enabled", 1):
            return ChannelHealth(False, "This chat is switched off.", now)
        if not _session.allowed_list(inbox.settings.get("allowed_origins")):
            return ChannelHealth(False, "Add the website where the chat will appear. Until then the chat stays hidden.", now)
        return ChannelHealth(True, "The chat is on and ready for the websites you listed.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return ReplyWindow(open=True, reason=None, needs_template=False)
