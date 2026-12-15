"""Public API channel (design 8.1). Owner: CA3.

Inbound: the Company's own server posts customer messages with an API key (header ``X-Reckon-Key: rsk_<inbox>_<secret>``; ``Authorization: Bearer`` works only where the proxy lets it through).
The key is shown once, only its SHA-256 is stored, and it can be rotated. Duplicates are safe because ``external_id`` is
the idempotency key at intake. Outbound: replies are posted to the Company's own webhook address, signed with the same
HMAC scheme every other Reckon webhook uses (``webhooks/verify.py``), over an SSRF-safe connection.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import string
from collections.abc import Callable
from datetime import datetime, timezone

from reckon_sales_agent.conversations.channels.base import classify_http, idempotency_key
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
from reckon_sales_agent.webhooks import verify as wv

KEY_PATTERN = re.compile(r"^rsk_([A-Za-z0-9]{6,40})_([A-Za-z0-9]{32,64})$")
EXTERNAL_ID = re.compile(r"^[A-Za-z0-9_\-.:@/]{1,120}$")
MAX_TEXT = 10000
FRESH_SECONDS = 300
SIGNATURE_HEADER = "Reckon-Webhook-Signature"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def new_api_key(inbox: str) -> tuple[str, str]:
    """(key, sha256 hex). Show the key once; store only the hash."""
    alphabet = string.ascii_letters + string.digits
    key = f"rsk_{inbox}_" + "".join(secrets.choice(alphabet) for _ in range(40))
    return key, hash_key(key)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def key_inbox(key: str) -> str | None:
    """The inbox name inside a key (so the server can find the stored hash without a table scan); None when malformed."""
    match = KEY_PATTERN.match(key or "")
    return match.group(1) if match else None


def key_matches(presented: str, stored_hash: str | None) -> bool:
    return bool(stored_hash) and bool(KEY_PATTERN.match(presented or "")) and hmac.compare_digest(
        hash_key(presented), str(stored_hash))


def bearer(headers: dict) -> str:
    """The key the caller presented: ``X-Reckon-Key: rsk_...`` (use this one: Frappe v16 rejects an ``Authorization`` header
    it does not know with a 401 before our code runs) or, where a proxy lets it through, ``Authorization: Bearer rsk_...``."""
    for name, value in (headers or {}).items():
        if str(name).lower() == "x-reckon-key" and str(value).strip():
            return str(value).strip()[:200]
    for name, value in (headers or {}).items():
        if str(name).lower() == "authorization":
            parts = str(value).split(None, 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                return parts[1].strip()[:200]
    return ""


def header(headers: dict, wanted: str) -> str | None:
    for name, value in (headers or {}).items():
        if str(name).lower() == wanted.lower():
            return str(value)
    return None


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _text(value, limit: int) -> str:
    return _CONTROL.sub("", value).strip()[:limit] if isinstance(value, str) else ""


def default_webhook_resolver(inbox: InboxRef) -> tuple[str, str] | None:
    """(url, secret) from the Company's Sales Webhook Subscription named in the inbox's ``external_ref``."""
    import frappe

    name = inbox.settings.get("external_ref")
    if not name:
        return None
    row = frappe.db.get_value("Sales Webhook Subscription", name, ["company", "url", "active"], as_dict=True)
    if not row or row.company != inbox.company or not row.active:
        return None
    secret = frappe.get_doc("Sales Webhook Subscription", name).get_password("secret", raise_exception=False) or ""
    return row.url, secret


def default_transport(url: str, body: bytes, headers: dict) -> int:
    """POST over a connection checked against private addresses; no redirects; 10 s."""
    import requests

    from reckon_sales_agent.research.url_safety import UnsafeURL, validate_url

    try:
        validate_url(url)
    except UnsafeURL:
        raise ChannelError("The webhook address is not a public https address.") from None
    try:
        return requests.post(url, data=body, headers=headers, timeout=10, allow_redirects=False).status_code
    except requests.RequestException:
        raise ChannelError("The webhook address did not answer.") from None


class ApiAdapter:
    channel_type: ChannelType = "API"
    capabilities = ChannelCapabilities(attachments=False, reply_window_hours=None, templates=False, typing=False,
                                       read_receipts=False)

    def __init__(self, webhook_resolver: Callable[[InboxRef], tuple[str, str] | None] | None = None,
                 transport: Callable[[str, bytes, dict], int] | None = None,
                 clock: Callable[[], datetime] | None = None):
        self._resolve = webhook_resolver or default_webhook_resolver
        self._transport = transport or default_transport
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        """Bearer key for this inbox, and (when a timestamp header is sent) a fresh request. Same answer for every failure."""
        presented = bearer(request.headers)
        if key_inbox(presented) != inbox.name or not key_matches(presented, inbox.settings.get("api_key_hash")):
            return False
        stamp = header(request.headers, "X-Reckon-Timestamp")
        if stamp is not None:
            if not stamp.isdigit() or len(stamp) > 11 or abs(self._clock().timestamp() - int(stamp)) > FRESH_SECONDS:
                return False
        return True

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        try:
            wv.check_size(None, request.body, 64 * 1024)
            data = json.loads(request.body.decode("utf-8"))
        except wv.WebhookRejected:
            raise ChannelError("The request is too large.") from None
        except (ValueError, UnicodeDecodeError):
            raise ChannelError("The request body is not valid JSON.") from None
        if not isinstance(data, dict):
            raise ChannelError("The request body must be a JSON object.")
        external = str(data.get("external_id") or "")
        if not EXTERNAL_ID.match(external):
            raise ChannelError("external_id is required: 1 to 120 letters, digits or - _ . : @ /")
        sender = data.get("sender") if isinstance(data.get("sender"), dict) else {}
        sender_id = _text(sender.get("id"), 120)
        if not sender_id:
            raise ChannelError("sender.id is required.")
        text = _text(data.get("text"), MAX_TEXT)
        if not text:
            raise ChannelError("text is required.")
        thread = _text(data.get("thread_id"), 120) or sender_id
        email = _text(sender.get("email"), 254).lower() or None
        if email and not re.match(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$", email):
            raise ChannelError("sender.email does not look like an email address.")
        at = self._clock()
        sent = data.get("sent_at")
        if isinstance(sent, str):
            try:
                parsed = _utc(datetime.fromisoformat(sent.replace("Z", "+00:00")))
                if abs((parsed - at).total_seconds()) < 7 * 86400:
                    at = parsed  # a believable time only
            except ValueError:
                pass
        language = data.get("language") if data.get("language") in ("en", "bn") else None
        return [InboundMessage(
            channel="API", inbox=inbox.name, external_id=f"api:{external}", thread_ref=thread, sender_ref=sender_id,
            sender_name=_text(sender.get("name"), 80) or None, sender_email=email,
            sender_phone=re.sub(r"[^\d+]", "", _text(sender.get("phone"), 20)) or None, text=text, html=None, at=at,
            language=language, verified_identity=bool(sender.get("verified")), meta={})]

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        target = self._resolve(inbox)
        if not target or not target[0]:
            return SendResult(ok=False, external_id=None, error="Add the webhook address where replies should be sent.",
                              retryable=False)
        url, secret = target
        if not url.lower().startswith("https://"):
            return SendResult(ok=False, external_id=None, error="The webhook address must start with https://",
                              retryable=False)
        key = idempotency_key(message.message)
        body = json.dumps({
            "event": "conversation.reply", "at": self._clock().isoformat(), "idempotency_key": key,
            "data": {"message": message.message, "conversation": message.conversation, "text": message.text,
                     "reply_to": message.reply_to_external_id,
                     "attachments": [{"name": a.name, "mime": a.mime, "size": a.size} for a in message.attachments]},
        }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
        if secret:
            headers[SIGNATURE_HEADER] = wv.header_value(secret, body, int(self._clock().timestamp()))
        try:
            status = self._transport(url, body, headers)
        except ChannelError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=True)
        ok, retryable = classify_http(status)
        if ok:
            return SendResult(ok=True, external_id=key, error=None)
        return SendResult(ok=False, external_id=None, retryable=retryable,
                          error=f"Your server answered with error {status}." + (" We will try again." if retryable else ""))

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = self._clock()
        if not inbox.settings.get("api_key_hash"):
            return ChannelHealth(False, "Create an API key so your server can send messages in.", now)
        if not inbox.settings.get("external_ref"):
            return ChannelHealth(True, "Messages can come in. Add a webhook address to receive replies.", now)
        return ChannelHealth(True, "Messages come in with the API key and replies go to your webhook.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return ReplyWindow(open=True, reason=None, needs_template=False)
