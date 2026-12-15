"""The website widget's server logic (design 8.2). Owner: CA3. No Frappe import at module level.

Every public endpoint in ``api_v1_conversations_public`` is a thin shell over a function here. The functions take a
``Services`` bundle (the store, intake, Drive, realtime, mail), so the security rules are tested with in-memory fakes and
the same code runs on the site with ``store.frappe_services()``.

Rules this module keeps, in order, for every call after the first one:
1. rate limit by IP hash first (a request that is over the limit never touches the token or the database);
2. the token is verified (uniform error for forged, expired, revoked, wrong inbox);
3. the Company comes from the stored session row, never from the request;
4. the thread read or written is the one whose ``visitor_session`` equals the token's session id, nothing else.
"""

from __future__ import annotations

import re
import secrets
import string
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Protocol

from reckon_sales_agent.conversations.channels import web
from reckon_sales_agent.conversations.errors import ChannelError, InvalidToken
from reckon_sales_agent.conversations.types import (
    AttachmentRef,
    ConvEvent,
    InboundMessage,
    ReceiveResult,
)
from reckon_sales_agent.conversations.widget import abuse, review, uploads
from reckon_sales_agent.conversations.widget import config as widget_config
from reckon_sales_agent.conversations.widget import session as sessions

NOT_AVAILABLE = "Chat is not available right now."
TRY_LATER = "We could not send that. Please try again in a moment."
TOO_FAST = "You are sending messages very quickly. Please wait a moment."
CAPTCHA_NEEDED = "Please confirm you are a person, then send your message again."
CAPTCHA_FAILED = "We could not confirm you are a person. Please try again."
CAPTCHA_MODES_ON = ("On suspicion", "Always")
MAX_TEXT = web.MAX_TEXT
POLL_LIMIT = 50
TICKET_SECONDS = 600
POLL_HINT_OPEN = 4
POLL_HINT_IDLE = 20
_SESSION_ALPHABET = string.ascii_letters + string.digits
_TICKET = re.compile(r"^[A-Za-z0-9]{24}$")
_MESSAGE_ID = re.compile(r"^[A-Za-z0-9_\-. ]{1,140}$")


class WidgetError(Exception):
    """A refusal with a plain public sentence and an HTTP status. Never carries a token, a body or a Company."""

    def __init__(self, status: int, message: str, retry_after: int = 0, code: str | None = None):
        super().__init__(message)
        self.status, self.message, self.retry_after, self.code = status, message, retry_after, code


class Store(Protocol):
    def config_by_key(self, public_key: str) -> tuple[dict, dict] | None: ...
    def config_by_inbox(self, company: str, inbox: str) -> tuple[dict, dict] | None: ...
    def get_session(self, session_id: str) -> dict | None: ...
    def create_session(self, company: str, inbox: str, session_id: str, ip_hash: str, user_agent: str,
                       page_url: str | None, now: datetime) -> None: ...
    def touch_session(self, session_id: str, now: datetime, expires_at: datetime) -> None: ...
    def block_session(self, session_id: str, score: float) -> None: ...
    def hold_message(self, company: str, session_id: str, item: dict) -> None: ...
    def mark_captcha_passed(self, session_id: str) -> None: ...
    def conversation_for_session(self, company: str, session_id: str) -> str | None: ...
    def link_conversation(self, company: str, session_id: str, conversation: str) -> None: ...
    def recent_incoming(self, company: str, session_id: str, limit: int) -> list[tuple[str, datetime, str]]: ...
    def list_messages(self, company: str, session_id: str, after: str | None, limit: int) -> list[dict]: ...
    def mark_seen(self, company: str, session_id: str, up_to: str) -> int: ...
    def put_ticket(self, ticket: str, value: dict, ttl: int) -> None: ...
    def pop_ticket(self, ticket: str) -> dict | None: ...
    def get_ticket(self, ticket: str) -> dict | None: ...


@dataclass
class Services:
    store: Store
    receive: Callable[[str, InboundMessage], ReceiveResult]
    upload: Callable[[str, str, str, bytes], AttachmentRef]
    publish: Callable[[str, ConvEvent], None]
    submit_csat: Callable[[str, int, str | None], bool]
    send_mail: Callable[[str, str, str], None]
    now: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))
    on_rate_limited: Callable[[str, str], None] | None = None  # (kind, inbox) for the metrics page; never raises
    verify_captcha: Callable[[str, str, str], bool] | None = None  # (company, inbox, visitor's answer) -> person?; never raises


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def new_session_id() -> str:
    return "".join(secrets.choice(_SESSION_ALPHABET) for _ in range(32))


# --------------------------------------------------------------------------- shared steps


def _limit(svc: Services, company: str, inbox: str, session_id: str | None, ip_hash: str, kind: str, limits: dict | None) -> None:
    ok, retry = abuse.allow_request(company, inbox, session_id, ip_hash, kind, svc.now(), limits)
    if not ok:
        if svc.on_rate_limited:
            try:
                svc.on_rate_limited(kind, inbox)
            except Exception:  # noqa: BLE001
                pass
        raise WidgetError(429, TOO_FAST, retry)


def _authenticate(svc: Services, token: str, ip_hash: str, kind: str) -> tuple[dict, dict, dict, object]:
    """(session row, widget config, inbox row, claims) for a good token, or raise. The IP limit runs before the token check."""
    # A first, token-free IP count so a flood of forged tokens is limited like any other flood.
    ok, retry = abuse.allow_request("-", "-", None, ip_hash, "preauth", svc.now(), None)
    if not ok:
        raise WidgetError(429, TOO_FAST, retry)
    try:
        claims = sessions.verify_token(token, svc.now())
    except InvalidToken as exc:
        raise WidgetError(401, exc.message_for_user) from None
    row = svc.store.get_session(claims.session_id)
    if (not row or row["inbox"] != claims.inbox or int(row.get("token_version") or 1) != claims.token_version
            or (row.get("expires_at") and _aware(row["expires_at"]) <= _aware(svc.now()))):
        raise WidgetError(401, sessions.UNIFORM_MESSAGE)
    found = svc.store.config_by_inbox(row["company"], row["inbox"])  # the Company is the row's, checked against the inbox's
    if not found or found[1].get("company") != row["company"]:
        raise WidgetError(404, NOT_AVAILABLE)
    cfg, inbox = found
    limits = abuse.limits_from_config(cfg)
    if kind not in ("poll",):
        _limit(svc, row["company"], row["inbox"], row["session_id"], ip_hash, kind, limits)
    return row, cfg, inbox, claims


def _fresh_token(svc: Services, row: dict, claims) -> str:
    """Slide the token's lifetime (up to the hard cap) and the session's expiry."""
    token = sessions.issue_token(row["inbox"], row["session_id"], svc.now(), int(row.get("token_version") or 1),
                                 issued_at=claims.issued_at if claims else _aware(row.get("created_at") or svc.now()))
    exp = svc.now() + sessions.TOKEN_LIFETIME
    svc.store.touch_session(row["session_id"], svc.now(), exp)
    return token


def _refresh_if_due(svc: Services, row: dict, claims) -> str | None:
    """A new token when less than 12 hours of the current one are left (the page swaps it in), else None."""
    if _aware(claims.expires_at) - _aware(svc.now()) < timedelta(hours=12):
        return _fresh_token(svc, row, claims)
    return None


def public_payload(cfg: dict, inbox: dict) -> dict:
    view = widget_config.public_view(cfg, inbox, widget_config.inbox_open_now(inbox))
    data = asdict(view)
    data.pop("public_key", None)
    mode = cfg.get("offhours_mode") or "Show away message"
    data["away_message"] = (inbox.get("away_message") or "") if not view.open_now and mode != "Hide" else ""
    data["offhours_mode"] = mode
    data["hidden"] = (not view.open_now) and mode == "Hide"
    data["max_text"] = MAX_TEXT
    data["max_files"] = uploads.MAX_PER_MESSAGE
    data["captcha"] = _captcha_public(cfg)
    return data


def captcha_enabled(cfg: dict) -> bool:
    """The check is on only when a mode is chosen and the site key is set (the secret is checked where it is read)."""
    return (cfg.get("captcha_mode") in CAPTCHA_MODES_ON) and bool(cfg.get("turnstile_site_key"))


def _captcha_public(cfg: dict) -> dict | None:
    """What the page needs to draw the challenge: the publishable site key only, never the secret."""
    if not captcha_enabled(cfg):
        return None
    return {"site_key": cfg["turnstile_site_key"], "mode": "always" if cfg.get("captcha_mode") == "Always" else "suspicion"}


def _message_view(row: dict) -> dict:
    return {"id": row["id"], "from": row["from"], "text": row["text"], "at": row["at"],
            "files": [{"name": f.get("name"), "size": f.get("size")} for f in row.get("files") or []]}


# --------------------------------------------------------------------------- endpoints' logic


def open_session(svc: Services, public_key: str, token: str | None, ip_hash: str, user_agent: str,
                 page_url: str | None) -> dict:
    """Config plus a session token. A good token resumes the session (and slides it); anything else starts a new one."""
    found = svc.store.config_by_key(public_key)
    if not found:
        # A guess counts against the same per-address "open" limit as a real key, so guessing is throttled and, once
        # limited, a made-up key gets the same 429 as a real one.
        _limit(svc, "-", "-", None, ip_hash, "open", None)
        raise WidgetError(404, NOT_AVAILABLE)  # one answer for unknown, malformed, switched-off and no-origin keys
    cfg, inbox = found
    company, inbox_name = inbox["company"], inbox["name"]
    if token:
        try:
            claims = sessions.verify_token(token, svc.now())
            row = svc.store.get_session(claims.session_id)
            if (row and row["company"] == company and row["inbox"] == inbox_name and int(row.get("token_version") or 1) == claims.token_version):
                _limit(svc, company, inbox_name, row["session_id"], ip_hash, "poll", None)
                return {"config": public_payload(cfg, inbox), "token": _fresh_token(svc, row, claims), "resumed": True,
                        "messages": [_message_view(m) for m in svc.store.list_messages(company, row["session_id"], None,
                                                                                         POLL_LIMIT)],
                        "poll_seconds": POLL_HINT_OPEN}
        except InvalidToken:
            pass  # expired or forged: start fresh, without saying why
    _limit(svc, company, inbox_name, None, ip_hash, "open", abuse.limits_from_config(cfg))
    session_id = new_session_id()
    svc.store.create_session(company, inbox_name, session_id, ip_hash, _ua_class(user_agent), web.strip_url(page_url),
                             svc.now())
    row = {"session_id": session_id, "company": company, "inbox": inbox_name, "token_version": 1,
           "created_at": svc.now()}
    return {"config": public_payload(cfg, inbox), "token": _fresh_token(svc, row, None), "resumed": False, "messages": [],
            "poll_seconds": POLL_HINT_OPEN}


def _ua_class(user_agent: str) -> str:
    """A coarse class only (never the full string): mobile, desktop, bot, other."""
    ua = (user_agent or "").lower()
    if re.search(r"bot|crawl|spider|curl|python|wget|headless", ua):
        return "bot"
    if "mobile" in ua or "android" in ua or "iphone" in ua:
        return "mobile"
    return "desktop" if ua else "other"


def send_message(svc: Services, token: str, text: str, client_id: str, ip_hash: str, prechat: dict | None = None,
                 signals: dict | None = None, attachments: list | None = None, page_url: str | None = None,
                 locale: str | None = None, captcha: str | None = None) -> dict:
    """A visitor's message. Held-back spam answers "ok" so a spammer learns nothing; real problems say what to fix."""
    row, cfg, inbox, claims = _authenticate(svc, token, ip_hash, "send")
    company, inbox_name, sid = row["company"], row["inbox"], row["session_id"]
    clean = web.clean_text(text)
    if not clean:
        raise WidgetError(400, "Write a message.")
    if len(clean) > MAX_TEXT:
        raise WidgetError(400, f"Please keep your message under {MAX_TEXT} characters.")
    if not web.CLIENT_ID.fullmatch(client_id or ""):
        raise WidgetError(400, "The message could not be read.")
    details, error = web.visitor_details(prechat)
    if error:
        raise WidgetError(400, error)
    has_conversation = svc.store.conversation_for_session(company, sid)
    mode = cfg.get("collect_email_mode") or "Off"
    if mode == "Required" and not has_conversation and not details.get("email"):
        raise WidgetError(400, "Please enter your email address so we can reply if you leave.")
    if cfg.get("consent_text") and (details.get("email") or details.get("phone") or details.get("name")) \
            and not details.get("consent"):
        raise WidgetError(400, "Please tick the box to agree before we save your details.")
    if row.get("blocked"):
        return {"id": None, "at": svc.now().isoformat(), "poll_seconds": POLL_HINT_IDLE}
    recent = svc.store.recent_incoming(company, sid, 10)
    external = f"web:{sid}:{client_id}"
    retry_of_stored = any(r[2].endswith(external) for r in recent)  # the same message again (a network retry): intake dedupes it
    signals = dict(signals or {})
    signals["seconds_since_last"] = (svc.now() - _aware(recent[0][1])).total_seconds() if recent else 3600.0
    signals["messages_last_minute"] = sum(1 for r in recent if (svc.now() - _aware(r[1])).total_seconds() < 60)
    score = 0.0 if retry_of_stored else abuse.spam_score(clean, [r[0] for r in recent], signals)
    verdict = abuse.spam_verdict(score)
    consent_version = _consent_version(cfg) if details.get("consent") else None
    if verdict == "block":
        _hold(svc, company, sid, clean, score, verdict, client_id, details, page_url, locale, consent_version)
        svc.store.block_session(sid, score)
        return {"id": None, "at": svc.now().isoformat(), "poll_seconds": POLL_HINT_IDLE}  # held back; staff review it
    if captcha_enabled(cfg) and svc.verify_captcha and not row.get("captcha_passed") \
            and (cfg.get("captcha_mode") == "Always" or verdict == "hide"):
        # A person proves they are one instead of being held: only a real answer lifts the hold, and it is checked here.
        if not captcha:
            raise WidgetError(428, CAPTCHA_NEEDED, code="captcha_needed")
        try:
            human = bool(svc.verify_captcha(company, inbox_name, captcha))
        except Exception:  # noqa: BLE001
            human = False
        if not human:
            raise WidgetError(400, CAPTCHA_FAILED, code="captcha_needed")
        row["captcha_passed"] = 1
        try:
            svc.store.mark_captcha_passed(sid)
        except Exception:  # noqa: BLE001
            pass
        verdict = "ok"
    if verdict != "ok":
        _hold(svc, company, sid, clean, score, verdict, client_id, details, page_url, locale, consent_version)
        return {"id": None, "at": svc.now().isoformat(), "poll_seconds": POLL_HINT_IDLE}  # held back; staff review it
    refs = _take_tickets(svc, sid, cfg, inbox, attachments)
    inbound = web.build_inbound(inbox_name, sid, client_id, clean, svc.now(), details, page_url, locale or cfg.get("locale_default"),
                                refs, consent_version)
    try:
        result = svc.receive(company, inbound)
    except Exception:  # noqa: BLE001 - the service stores the message before anything that can fail; the visitor may retry safely
        raise WidgetError(503, TRY_LATER) from None
    try:  # the visitor's thread is found again by this link (resume, poll); a failure must not lose the message
        svc.store.link_conversation(company, sid, result.conversation)
    except Exception:  # noqa: BLE001
        pass
    out = {"id": result.message, "at": svc.now().isoformat(), "duplicate": bool(result.duplicate),
           "poll_seconds": POLL_HINT_OPEN}
    refreshed = _refresh_if_due(svc, row, claims)
    if refreshed:
        out["token"] = refreshed
    return out


def _hold(svc: Services, company: str, sid: str, text: str, score: float, verdict: str, client_id: str, details: dict,
          page_url: str | None, locale: str | None, consent_version: str | None) -> None:
    """Keep a held-back message for staff to review. A storage problem must never change what the visitor sees."""
    try:
        svc.store.hold_message(company, sid, review.new_item(text, score, verdict, client_id, details, page_url, locale,
                                                             consent_version, svc.now()))
    except Exception:  # noqa: BLE001
        pass


def _consent_version(cfg: dict) -> str:
    import hashlib

    return hashlib.sha256(str(cfg.get("consent_text") or "").encode("utf-8")).hexdigest()[:12]


def _take_tickets(svc: Services, sid: str, cfg: dict, inbox: dict, attachments) -> tuple[AttachmentRef, ...]:
    if not attachments:
        return ()
    if not (cfg.get("allow_visitor_attachments") and inbox.get("allow_attachments")):
        raise WidgetError(400, "Sending files is not turned on for this chat.")
    if not isinstance(attachments, list) or len(attachments) > uploads.MAX_PER_MESSAGE:
        raise WidgetError(400, f"You can send up to {uploads.MAX_PER_MESSAGE} files at a time.")
    refs: list[AttachmentRef] = []
    for ticket in attachments:
        value = svc.store.pop_ticket(ticket) if isinstance(ticket, str) and _TICKET.match(ticket) else None
        if not value or value.get("session_id") != sid or not value.get("ref"):
            raise WidgetError(400, "A file could not be found. Please attach it again.")  # another visitor's ticket looks the same
        refs.append(AttachmentRef(**value["ref"]))
    return tuple(refs)


def poll_messages(svc: Services, token: str, after: str | None, ip_hash: str) -> dict:
    """New messages for this visitor's own thread only. ``after`` is the ``at`` of the last message the page has."""
    row, _cfg, _inbox, claims = _authenticate(svc, token, ip_hash, "poll")
    _limit(svc, row["company"], row["inbox"], row["session_id"], ip_hash, "poll", None)
    cursor = after if isinstance(after, str) and re.match(r"^[0-9T:\-. +Z]{10,40}$", after) else None
    rows = svc.store.list_messages(row["company"], row["session_id"], cursor, POLL_LIMIT)
    svc.store.touch_session(row["session_id"], svc.now(), svc.now() + sessions.TOKEN_LIFETIME)
    out = {"messages": [_message_view(m) for m in rows], "poll_seconds": POLL_HINT_OPEN if rows else POLL_HINT_IDLE}
    refreshed = _refresh_if_due(svc, row, claims)
    if refreshed:
        out["token"] = refreshed
    return out


def mark_seen(svc: Services, token: str, up_to: str, ip_hash: str) -> dict:
    row, *_ = _authenticate(svc, token, ip_hash, "seen")
    if not isinstance(up_to, str) or not _MESSAGE_ID.match(up_to):
        raise WidgetError(400, "The request could not be read.")
    return {"seen": svc.store.mark_seen(row["company"], row["session_id"], up_to)}


def typing(svc: Services, token: str, ip_hash: str) -> dict:
    """Tell staff the visitor is typing (never raises on a realtime problem)."""
    row, *_ = _authenticate(svc, token, ip_hash, "typing")
    conversation = svc.store.conversation_for_session(row["company"], row["session_id"])
    if conversation:
        try:
            svc.publish(row["company"], ConvEvent(type="typing", conversation=conversation, inbox=row["inbox"],
                                                  at=svc.now()))
        except Exception:  # noqa: BLE001
            pass
    return {}


def attach_begin(svc: Services, token: str, name: str, mime: str, size: int, ip_hash: str) -> dict:
    """Check a file's name, type and size before its bytes are sent; returns a one-use ticket bound to this session."""
    row, cfg, inbox, _claims = _authenticate(svc, token, ip_hash, "attach")
    if not (cfg.get("allow_visitor_attachments") and inbox.get("allow_attachments")):
        raise WidgetError(400, "Sending files is not turned on for this chat.")
    try:
        size = int(size)
        clean = uploads.clean_name(name)
        expected_mime = uploads.extension_mime(clean)
    except (TypeError, ValueError):
        raise WidgetError(400, "The file could not be read.") from None
    except ChannelError as exc:
        raise WidgetError(400, exc.message_for_user) from None
    if size <= 0 or size > uploads.MAX_BYTES:
        raise WidgetError(400, "This file is larger than 5 MB.")
    ticket = "".join(secrets.choice(_SESSION_ALPHABET) for _ in range(24))
    svc.store.put_ticket(ticket, {"session_id": row["session_id"], "company": row["company"], "name": clean,
                                  "mime": expected_mime, "size": size, "ref": None}, TICKET_SECONDS)
    return {"upload": ticket}


def attach_finish(svc: Services, token: str, upload: str, data_b64: str, ip_hash: str) -> dict:
    """Receive the bytes for a ticket, prove the type from the content, store the file in Drive, return the ticket again.

    The browser later names the ticket in ``send_message``; the Drive id is never given to the browser.
    """
    row, *_ = _authenticate(svc, token, ip_hash, "attach")
    ticket = svc.store.get_ticket(upload) if isinstance(upload, str) and _TICKET.match(upload) else None
    if not ticket or ticket.get("session_id") != row["session_id"] or ticket.get("company") != row["company"] \
            or ticket.get("ref"):
        raise WidgetError(400, "This upload has expired. Please attach the file again.")
    try:
        data = uploads.decode_data(data_b64)
        if len(data) > int(ticket["size"]) + 3:
            raise ChannelError("The file is bigger than you said it would be.")
        name, mime = uploads.check_upload(ticket["name"], ticket["mime"], data)
        ref = svc.upload(row["company"], name, mime, data)
    except ChannelError as exc:
        svc.store.pop_ticket(upload)
        raise WidgetError(400, exc.message_for_user) from None
    ticket["ref"] = {"drive_file_id": ref.drive_file_id, "name": ref.name, "mime": ref.mime, "size": ref.size,
                     "scan_state": ref.scan_state}
    svc.store.put_ticket(upload, ticket, TICKET_SECONDS)
    return {"upload": upload, "name": name, "size": len(data)}


def submit_csat(svc: Services, csat_token: str, rating, comment: str | None, ip_hash: str) -> dict:
    """The public rating page. One answer; the same reply for an unknown, used or expired link."""
    _limit(svc, "-", "csat", None, ip_hash, "csat", None)
    try:
        value = int(rating)
    except (TypeError, ValueError):
        raise WidgetError(400, "Choose a rating from 1 to 5.") from None
    if not 1 <= value <= 5:
        raise WidgetError(400, "Choose a rating from 1 to 5.")
    note = web.clean_text(comment)[:1000] if isinstance(comment, str) else None
    if not isinstance(csat_token, str) or not re.match(r"^[A-Za-z0-9_\-]{20,80}$", csat_token):
        raise WidgetError(410, "This link is no longer valid.")
    try:
        ok = svc.submit_csat(csat_token, value, note or None)
    except NotImplementedError:
        raise WidgetError(503, TRY_LATER) from None
    except Exception:  # noqa: BLE001
        raise WidgetError(503, TRY_LATER) from None
    if not ok:
        raise WidgetError(410, "This link is no longer valid.")
    return {"thanks": True}


def request_transcript(svc: Services, token: str, email: str, ip_hash: str) -> dict:
    """Email the visitor their own chat. Only their session's messages, to one address, a fixed plain template, two a day."""
    row, cfg, inbox, _claims = _authenticate(svc, token, ip_hash, "transcript")
    address = web.clean_text(email).lower()
    if not web.EMAIL.fullmatch(address):
        raise WidgetError(400, "That email address does not look right.")
    messages = svc.store.list_messages(row["company"], row["session_id"], None, 200)
    if not messages:
        raise WidgetError(400, "There is no conversation to send yet.")
    title = (cfg.get("title") or inbox.get("title") or "our team")[:60]
    lines = [f"{'You' if m['from'] == 'you' else title}: {m['text']}" for m in messages if m.get("text")]
    body = "\n\n".join(lines)[:20000]
    try:
        svc.send_mail(address, f"Your chat with {title}", body)
    except Exception:  # noqa: BLE001
        raise WidgetError(503, TRY_LATER) from None
    return {"sent": True}


def retry_hint(delta: timedelta | None = None) -> int:
    return int((delta or timedelta(seconds=POLL_HINT_OPEN)).total_seconds())
