"""Public (guest) endpoints of Conversations: the website widget, the rating page and the API channel (design 7, 8.2).

Rules every function here follows:
* POST only, body is JSON sent as ``text/plain`` (so browsers make no pre-flight request and a cross-site form cannot
  carry a header we trust). The visitor token is in the body, never in a URL or a header, never a cookie.
* The Company is never read from the request: a public key or a token leads to an inbox, and the inbox owns the Company.
* The IP is only used as a salted hash. Nothing secret or personal is logged; errors are plain sentences.
* ``Frappe's rate_limit`` runs first, then the layered caps in ``conversations.widget.abuse``.

All logic lives in ``conversations/widget/service.py``; these functions only read the request and shape the answer.
"""

from __future__ import annotations

import json

import frappe
from frappe.rate_limiter import rate_limit
from werkzeug.wrappers import Response

from reckon_sales_agent.conversations import i18n
from reckon_sales_agent.conversations.channels import api as api_channel
from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.widget import abuse, service
from reckon_sales_agent.conversations.widget.store import frappe_services, ip_hash_today

SMALL_BODY = 16 * 1024
UPLOAD_BODY = 8 * 1024 * 1024
API_BODY = 64 * 1024
UNREADABLE = "The request could not be read."


def _reply(ok: bool, data: dict | None = None, error: str | None = None, status: int = 200, retry_after: int = 0,
           code: str | None = None) -> Response:
    body = {"ok": ok}
    if ok:
        body["data"] = data or {}
    else:
        body["error"] = i18n.shown(error or "Something went wrong.")
        if retry_after:
            body["retry_after"] = int(retry_after)
        if code:
            body["code"] = code  # a fixed word the page reacts to (for example "captcha_needed"), never data
    response = Response(json.dumps(body, default=str, ensure_ascii=False), status=status, mimetype="application/json")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if retry_after:
        response.headers["Retry-After"] = str(int(retry_after))
    return response


def _body(limit: int = SMALL_BODY) -> dict:
    """The JSON object in the request body. Refuses a wrong content type or a big body before reading it."""
    kind = (frappe.request.content_type or "").split(";")[0].strip().lower()
    if kind != "text/plain":
        raise service.WidgetError(415, UNREADABLE)
    length = frappe.request.content_length
    if length is not None and length > limit:
        raise service.WidgetError(413, "That is too large.")
    raw = frappe.request.get_data(cache=False) or b""
    if len(raw) > limit:
        raise service.WidgetError(413, "That is too large.")
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        raise service.WidgetError(400, UNREADABLE) from None
    if not isinstance(data, dict):
        raise service.WidgetError(400, UNREADABLE)
    return data


def _run(handler, limit: int = SMALL_BODY) -> Response:
    """Parse, run one service function, turn a refusal into a plain JSON answer. Anything unexpected is a generic 500."""
    try:
        data = _body(limit)
        result = handler(frappe_services(), data, ip_hash_today())
        frappe.db.commit()
        return _reply(True, result)
    except service.WidgetError as exc:
        frappe.db.rollback()
        return _reply(False, error=exc.message, status=exc.status, retry_after=exc.retry_after, code=exc.code)
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        frappe.log_error(title="Chat widget request failed")  # no body, no token: the traceback only
        return _reply(False, error=service.TRY_LATER, status=500)


def _s(value, limit: int = 600) -> str:
    return value[:limit] if isinstance(value, str) else ""


# --------------------------------------------------------------------------- widget


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=240, seconds=60)
def widget_open():
    """Start or resume a chat. Body: ``{key, token?, page_url?}``. Answers the public settings and a signed token."""
    def go(svc, data, ip_hash):
        return service.open_session(svc, _s(data.get("key"), 40), _s(data.get("token")) or None, ip_hash,
                                    frappe.get_request_header("User-Agent") or "", _s(data.get("page_url"), 500))
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=60, seconds=60)
def widget_send():
    """A visitor's message. Body: ``{token, text, client_id, prechat?, hp?, typing_ms?, attachments?, page_url?, locale?,
    captcha?}``. ``captcha`` is the answer of the human check, only when the chat asked for it."""
    def go(svc, data, ip_hash):
        signals = {"honeypot": _s(data.get("hp"), 100), "typing_ms": data.get("typing_ms")}
        attachments = data.get("attachments") if isinstance(data.get("attachments"), list) else None
        return service.send_message(svc, _s(data.get("token")), data.get("text") if isinstance(data.get("text"), str) else "",
                                    _s(data.get("client_id"), 80), ip_hash, data.get("prechat"), signals, attachments,
                                    _s(data.get("page_url"), 500), _s(data.get("locale"), 5),
                                    _s(data.get("captcha"), 2048) or None)
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=600, seconds=60)
def widget_poll():
    """New messages for this visitor only. Body: ``{token, after?}``."""
    def go(svc, data, ip_hash):
        return service.poll_messages(svc, _s(data.get("token")), _s(data.get("after"), 40) or None, ip_hash)
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60)
def widget_seen():
    """The visitor has read up to a message. Body: ``{token, up_to}``."""
    def go(svc, data, ip_hash):
        return service.mark_seen(svc, _s(data.get("token")), _s(data.get("up_to"), 140), ip_hash)
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60)
def widget_typing():
    """The visitor is typing. Body: ``{token}``."""
    def go(svc, data, ip_hash):
        return service.typing(svc, _s(data.get("token")), ip_hash)
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60)
def widget_attach_begin():
    """Announce a file before sending it. Body: ``{token, name, mime, size}``. Answers a one-use ``upload`` ticket."""
    def go(svc, data, ip_hash):
        return service.attach_begin(svc, _s(data.get("token")), _s(data.get("name"), 200), _s(data.get("mime"), 100),
                                    data.get("size"), ip_hash)
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60)
def widget_attach_finish():
    """Send the file's bytes (base64) for a ticket. Body: ``{token, upload, data}``."""
    def go(svc, data, ip_hash):
        return service.attach_finish(svc, _s(data.get("token")), _s(data.get("upload"), 40),
                                     data.get("data") if isinstance(data.get("data"), str) else "", ip_hash)
    return _run(go, UPLOAD_BODY)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=300)
def widget_transcript():
    """Email the visitor their own chat. Body: ``{token, email}``."""
    def go(svc, data, ip_hash):
        return service.request_transcript(svc, _s(data.get("token")), _s(data.get("email"), 254), ip_hash)
    return _run(go)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=300)
def csat_submit():
    """The rating page's answer. Body: ``{token, rating, comment?}`` (the one-use rating link's token)."""
    def go(svc, data, ip_hash):
        return service.submit_csat(svc, _s(data.get("token"), 100), data.get("rating"),
                                   data.get("comment") if isinstance(data.get("comment"), str) else None, ip_hash)
    return _run(go)


# --------------------------------------------------------------------------- API channel (server to server)


def _api_denied() -> Response:
    return _reply(False, error="The API key is not valid.", status=401)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=600, seconds=60)
def api_channel_post():
    """The Company's server sends a customer message in. ``X-Reckon-Key: rsk_...`` (Frappe v16 rejects an unknown ``Authorization`` header); body is the JSON message.

    The key finds the inbox, the inbox owns the Company. The same answer comes for a missing, wrong, wrong-inbox,
    switched-off and rotated key, and the compare takes the same work whether or not the inbox exists.
    """
    from reckon_sales_agent.conversations import intake
    from reckon_sales_agent.conversations.channels.base import get_adapter, load_inbox_ref
    from reckon_sales_agent.conversations.types import RawInbound

    headers = {"Authorization": frappe.get_request_header("Authorization") or "",
               "X-Reckon-Key": frappe.get_request_header("X-Reckon-Key") or "",
               "X-Reckon-Timestamp": frappe.get_request_header("X-Reckon-Timestamp") or ""}
    presented = api_channel.bearer(headers)
    inbox_name = api_channel.key_inbox(presented)
    row = frappe.db.get_value("Conv Inbox", inbox_name, ["company", "channel_type", "enabled"], as_dict=True) \
        if inbox_name else None
    if not row or row.channel_type != "API" or not row.enabled:
        api_channel.key_matches(presented, "0" * 64)  # same work as a real compare
        return _api_denied()
    try:
        ip = ip_hash_today()
        ok, retry = abuse.allow_request(row.company, inbox_name, None, ip, "api", frappe_services().now())
        if not ok:
            return _reply(False, error="Too many requests. Please slow down.", status=429, retry_after=retry)
        ref = load_inbox_ref(row.company, inbox_name)
        adapter = get_adapter("API")
        length = frappe.request.content_length
        if length is not None and length > API_BODY:
            return _reply(False, error="That is too large.", status=413)
        raw = RawInbound(headers=headers, body=frappe.request.get_data(cache=False) or b"")
        if not adapter.verify_inbound(raw, ref):
            return _api_denied()
        messages = adapter.parse_inbound(raw, ref)
    except ChannelError as exc:
        return _reply(False, error=exc.message_for_user, status=400)
    frappe.set_user("Administrator")  # a verified Company API call: the system records it for the Company
    accepted = duplicates = 0
    try:
        for message in messages[:20]:
            result = intake.receive_message(row.company, message)
            duplicates += 1 if result.duplicate else 0
            accepted += 0 if result.duplicate else 1
        frappe.db.commit()
    except NotImplementedError:
        frappe.db.rollback()
        return _reply(False, error="Conversations is not ready on this site yet.", status=503)
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        frappe.log_error(title="API channel message failed")
        return _reply(False, error=service.TRY_LATER, status=500)
    return _reply(True, {"accepted": accepted, "duplicates": duplicates})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=600, seconds=60)
def telegram_webhook(inbox: str = ""):
    """Telegram's updates for one bot. The secret Telegram sends back in ``X-Telegram-Bot-Api-Secret-Token`` is the
    credential; the same plain "denied" answer comes for an unknown inbox, a wrong secret and a switched-off inbox."""
    from reckon_sales_agent.conversations import intake
    from reckon_sales_agent.conversations.channels.base import get_adapter, load_inbox_ref
    from reckon_sales_agent.conversations.types import RawInbound

    denied = _reply(False, error="Not allowed.", status=401)
    row = frappe.db.get_value("Conv Inbox", str(inbox)[:140], ["company", "channel_type", "enabled"], as_dict=True) if inbox else None
    if not row or row.channel_type != "Telegram" or not row.enabled:
        return denied
    length = frappe.request.content_length
    if length is not None and length > API_BODY:
        return _reply(False, error="That is too large.", status=413)
    try:
        ref = load_inbox_ref(row.company, inbox)
        adapter = get_adapter("Telegram")
        raw = RawInbound(headers={"X-Telegram-Bot-Api-Secret-Token": frappe.get_request_header("X-Telegram-Bot-Api-Secret-Token") or ""},
                         body=frappe.request.get_data(cache=False) or b"")
        if not adapter.verify_inbound(raw, ref):
            return denied
        messages = adapter.parse_inbound(raw, ref)
    except ChannelError:
        return _reply(True, {"accepted": 0})  # unreadable: Telegram must not retry it forever
    frappe.set_user("Administrator")  # a verified bot update: the system records it for the Company
    try:
        for message in messages[:5]:
            intake.receive_message(row.company, message)
        frappe.db.commit()
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        frappe.log_error(title="Telegram message failed")
        return _reply(False, error=service.TRY_LATER, status=500)  # Telegram retries later; intake dedupes
    return _reply(True, {"accepted": len(messages)})


__all__ = ["telegram_webhook", "widget_open", "widget_send", "widget_poll", "widget_seen", "widget_typing", "widget_attach_begin",
           "widget_attach_finish", "widget_transcript", "csat_submit", "api_channel_post"]
