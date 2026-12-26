"""Notes, activity lines, human and assistant replies, drafts and delivery. Owner: CA1.

Outbound path (design 5.8): a person's reply is the approval (the person is the approver); an assistant or rule message
goes through ``agents.policy.decide`` first and becomes a draft unless the policy allows it; delivery is a background job
that re-checks the Company, suppression and the kill switch; a failure keeps the text and shows a plain reason.
Message text never goes to a log.
"""

from __future__ import annotations

import html as html_lib
import inspect
import json
import re
from datetime import timedelta
from html.parser import HTMLParser

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.i18n import Msg
from reckon_sales_agent.conversations.types import (
    AssistantAnswer,
    AttachmentRef,
    ConversationRef,
    InboxRef,
    OutboundMessage,
    SendDecision,
    SendOutcome,
    SendResult,
)

MAX_TEXT = 10000
MAX_NOTE = 5000
MAX_ATTACHMENTS = 5
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
REPLY_FILE_MAX = 10 * 1024 * 1024  # what the desk lets a person attach to one reply
REPLY_FILE_CHANNELS = frozenset({"Website"})  # the other channels' adapters do not carry files yet
UPLOAD_SECONDS = 900  # how long a started upload may wait for its bytes
FILE_SECONDS = 86400  # how long an uploaded file may wait to be sent with a reply
_UPLOAD_KEY, _FILE_KEY = "rsa_conv_upload:", "rsa_conv_file:"
# What a file must start with (None: plain text). Checked against the bytes, not the name the browser sent.
FILE_TYPES: dict[str, tuple[bytes, ...] | None] = {
    "image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG",), "image/gif": (b"GIF8",), "image/webp": (b"RIFF",),
    "application/pdf": (b"%PDF",), "text/plain": None,
    "audio/ogg": (b"OggS",), "audio/webm": (b"\x1a\x45\xdf\xa3",), "audio/mpeg": (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"),
    "audio/mp4": (b"\x00\x00\x00",),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (b"PK\x03\x04",),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (b"PK\x03\x04",),
}
OUTSIDE_MARKER = "outside_inbox"  # Sales Chat Message.account_id of a message a person sent outside the inbox (phone app, Desk form)
RATE_LINK_MARKER = "{{rate_link}}"  # a survey message keeps this marker; the one-use link is added only at delivery
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")


# --------------------------------------------------------------------------- pure


def clean_text(text: str | None, limit: int = MAX_TEXT) -> str:
    """Plain text with control characters removed and the length capped. Line breaks are kept."""
    return _CONTROL.sub("", str(text or "").replace("\r\n", "\n").replace("\r", "\n")).strip()[:limit]


def preview_text(text: str, limit: int = 140) -> str:
    """A one-line plain preview: markup and control characters removed, white space collapsed."""
    plain = html_lib.unescape(_TAG.sub(" ", _CONTROL.sub("", str(text or ""))))
    plain = _SPACE.sub(" ", plain).strip()
    return plain if len(plain) <= limit else plain[: max(limit - 1, 0)].rstrip() + "…"


_ALLOWED_TAGS = frozenset({"p", "br", "b", "strong", "i", "em", "u", "ul", "ol", "li", "blockquote", "pre", "code", "a",
                           "span", "div", "h1", "h2", "h3", "h4", "h5", "h6", "table", "thead", "tbody", "tr", "td",
                           "th", "hr", "sub", "sup", "s"})
_VOID = frozenset({"br", "hr"})
_DROP_CONTENT = frozenset({"script", "style", "iframe", "object", "embed", "svg", "math", "template", "noscript", "head",
                           "title", "form", "textarea", "select", "button"})
_URL_OK = re.compile(r"^(https?://|mailto:)", re.I)


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in _ALLOWED_TAGS:
            return
        extra = ""
        if tag == "a":
            href = next((v for k, v in attrs if k == "href" and v), "")
            href = _CONTROL.sub("", href).strip()
            href = re.sub(r"[\s​-‏]+", "", href)
            if _URL_OK.match(href):
                extra = f' href="{html_lib.escape(href, quote=True)}" rel="noopener noreferrer nofollow ugc"'
        self.out.append(f"<{tag}{extra}>")
        if tag not in _VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag in _DROP_CONTENT or self.skip or tag not in _ALLOWED_TAGS:
            return
        if tag in _VOID:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in _DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in _ALLOWED_TAGS or tag in _VOID:
            return
        if tag in self.stack:
            while self.stack:
                top = self.stack.pop()
                self.out.append(f"</{top}>")
                if top == tag:
                    break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html_lib.escape(_CONTROL.sub("", data), quote=False))

    def close(self):
        super().close()
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")


def sanitise_html(html: str) -> str:
    """Email HTML reduced to a small allowlist: no scripts, no event handlers, no images, links only http(s) or mailto."""
    cleaner = _Cleaner()
    cleaner.feed(str(html or "")[:200000])
    cleaner.close()
    return "".join(cleaner.out)


def attachments_json(attachments: tuple[AttachmentRef, ...]) -> str | None:
    if not attachments:
        return None
    return json.dumps([{"drive_file_id": a.drive_file_id, "name": a.name[:140], "mime": a.mime[:100], "size": int(a.size),
                        "scan_state": a.scan_state} for a in attachments], sort_keys=True)


def attachments_from(value: str | None) -> tuple[AttachmentRef, ...]:
    try:
        rows = json.loads(value or "[]")
        return tuple(AttachmentRef(str(r["drive_file_id"]), str(r.get("name") or "file"), str(r.get("mime") or ""),
                                   int(r.get("size") or 0), r.get("scan_state") or "Pending") for r in rows)
    except (ValueError, TypeError, KeyError, AttributeError):
        return ()


def check_attachments(attachments: tuple[AttachmentRef, ...], allowed: bool) -> None:
    if not attachments:
        return
    if not allowed:
        raise ValidationFailed("This inbox does not accept attachments.")
    if len(attachments) > MAX_ATTACHMENTS:
        raise ValidationFailed(Msg("Attach up to {0} files at a time.", MAX_ATTACHMENTS))
    for item in attachments:
        if not item.drive_file_id or item.size <= 0 or item.size > MAX_ATTACHMENT_BYTES:
            raise ValidationFailed("A file is empty or larger than 25 MB.")
        if item.scan_state == "Blocked":
            raise ValidationFailed("A file was blocked by the safety check.")


def clean_file_name(name: str) -> str:
    base = _CONTROL.sub("", str(name or "")).replace("\\", "/").rsplit("/", 1)[-1].strip()
    return re.sub(r"[^\w. \-()]", "_", base)[:100].strip("._ ") or "file"


def file_type_ok(mime: str, head: bytes) -> bool:
    """Pure: the bytes look like the type the person said (a renamed program does not pass as a picture)."""
    if mime not in FILE_TYPES:
        return False
    magic = FILE_TYPES[mime]
    if magic is None:
        return b"\x00" not in head
    return head.startswith(magic) or (mime == "audio/mp4" and head[4:8] == b"ftyp")


# --------------------------------------------------------------------------- Frappe side


def _adapter(channel_type: str):
    from reckon_sales_agent.conversations.channels import base

    return base.get_adapter(channel_type)


def _conv(company: str, conversation: str):
    from reckon_sales_agent.conversations import service

    return service.own(company, "Sales Conversation", conversation,
                       ["name", "inbox", "prospect", "status", "assigned_to", "first_reply_at", "ai_mode", "handoff_reason",
                        "last_inbound_at"])


def _inbox(company: str, name: str):
    from reckon_sales_agent.conversations import service

    return service.own(company, "Conv Inbox", name, ["name", "channel_type", "enabled", "allow_attachments",
                                                     "external_ref"])


def policy_context(company: str, prospect: str | None) -> dict:
    """Facts for ``agents.policy.decide``: suppression, consent and the kill switch. Never a model's confidence."""
    import frappe

    from reckon_sales_agent.campaigns.suppression import is_suppressed
    from reckon_sales_agent.usage import get_settings

    email = phone = None
    if prospect:
        row = frappe.db.get_value("Sales Prospect", prospect, ["email", "phone"], as_dict=True)
        email, phone = (row.email, row.phone) if row else (None, None)
    consent = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect},
                                  "consent_state") if prospect else None
    return {"suppressed": bool(is_suppressed(company, email=email, phone=phone, channel="Email")) if (email or phone)
            else False, "consent": False if consent == "Withdrawn" else None,
            "kill_switch": bool(get_settings(company).get("kill_switch")), "channel_allows": True}


def _blocked_reason(company: str, prospect: str | None) -> str | None:
    import frappe

    if prospect and frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect}, "blocked"):
        return "This contact is blocked."
    if policy_context(company, prospect)["suppressed"]:
        return "This contact asked not to be contacted."
    return None


def _window(company: str, conv, inbox, now):
    from reckon_sales_agent.conversations import service

    ref = ConversationRef(company=company, name=conv.name, inbox=inbox.name, channel=inbox.channel_type,
                          thread_ref="", last_inbound_at=service.as_utc(conv.last_inbound_at))
    return _adapter(inbox.channel_type).can_reply(ref, now)


def _insert(company: str, conv, inbox, **fields):
    import frappe

    from reckon_sales_agent.conversations import service

    now = service.to_site(service.utcnow())
    doc = frappe.get_doc({
        "doctype": "Sales Chat Message", "company": company, "conversation": conv.name, "prospect": conv.prospect,
        "channel": service.MESSAGE_CHANNEL.get(inbox.channel_type, "Web Chat"), "sent_at": now, **fields})
    return doc.insert(ignore_permissions=True)


def add_activity(company: str, conversation: str, text: str, actor: str | None = None) -> str:
    """A system line in the thread ("Assigned to ..."). Does not change the list order or the preview."""
    conv = _conv(company, conversation)
    inbox = _inbox(company, conv.inbox) if conv.inbox else None
    body = clean_text(text, 300)
    doc = _insert(company, conv, inbox or _NoInbox(), message_type="Activity", sender_type="System",
                  sender_user=actor if actor and "@" in actor else None, body_text=body, text=body, private=0)
    return doc.name


class _NoInbox:
    channel_type = "Website"
    name = ""


def add_note(company: str, conversation: str, actor: str, text: str, mentions: tuple[str, ...] = ()) -> str:
    """A private note: only staff see it, it is never sent to a channel, and a viewer never gets it."""
    import frappe

    from reckon_sales_agent.conversations import notify, service

    service.authorize(company, actor, "note", conversation)
    body = clean_text(text, MAX_NOTE)
    if not body:
        raise ValidationFailed("Write the note first.")
    conv = _conv(company, conversation)
    inbox = _inbox(company, conv.inbox)
    members = set(frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1,
                                                                     "user": ["in", list(mentions)[:20] or [""]]},
                                 pluck="user"))
    mentioned = sorted(m for m in set(mentions) if m in members)
    # A person is any signed-in user, "Administrator" too (it has no "@"); the system, rules and the assistant are not.
    person = bool(actor) and actor != "system" and not actor.startswith(("rule:", "assistant"))
    doc = _insert(company, conv, inbox, message_type="Note", sender_type="Agent" if person else "System",
                  sender_user=actor if person else None, body_text=body, text=body, private=1,
                  delivery_status=None, mentions_json=json.dumps(mentioned) if mentioned else None)
    frappe.db.set_value("Sales Conversation", conversation, "last_activity_at", service.to_site(service.utcnow()))
    for user in mentioned:
        if user != actor:
            notify.notify(company, user, "mention", conversation, "You were mentioned in a note")
    service.audit(company, conversation, "note_added", actor, service.actor_type_of(actor), {"message": doc.name})
    service._publish(company, conversation, conv.inbox, "message_created")
    return doc.name


def _enqueue_delivery(company: str, message: str) -> None:
    import frappe

    try:
        frappe.enqueue("reckon_sales_agent.conversations.messages.deliver", queue="short", enqueue_after_commit=True,
                       job_id=f"conv-send:{message}", deduplicate=True, company=company, message=message)
    except Exception:
        frappe.log_error(title="Could not queue a message for sending", message=f"message {message}")


def _store_outgoing(company: str, conv, inbox, text: str, sender_type: str, sender_user: str | None,
                    status: str, attachments, reply_to: str | None, ai_answer: str | None = None) -> str:
    import frappe

    from reckon_sales_agent.conversations import service

    now = service.to_site(service.utcnow())
    doc = _insert(company, conv, inbox, direction="Out", message_type="Outgoing", sender_type=sender_type,
                  sender_user=sender_user, body_text=text, text=text, private=0, delivery_status=status,
                  attachments_json=attachments_json(attachments), reply_to_message=reply_to or None,
                  ai_answer=ai_answer or None, contact_name=None)
    updates = {"last_activity_at": now, "last_message_preview": preview_text(text)}
    if status in ("Queued", "Sent"):
        if sender_type == "Agent" or not conv.get("handoff_reason"):
            updates["waiting_since"] = None  # an assistant reply does not stop a hand-over from waiting for a person
        if not conv.first_reply_at and sender_type == "Agent":
            updates["first_reply_at"] = now
    if sender_type == "Agent" and conv.ai_mode != "Human only":
        updates["ai_mode"] = "Human only"  # a person wrote: the assistant stays out until they hand it back
    frappe.db.set_value("Sales Conversation", conv.name, updates)
    return doc.name


def send_reply(company: str, conversation: str, actor: str, text: str, attachments: tuple[AttachmentRef, ...] = (),
               reply_to: str | None = None) -> SendOutcome:
    """A person's reply: stored, queued for delivery, never lost. The person sending it is the approver."""
    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "reply", conversation)
    body = clean_text(text)
    if not body and not attachments:
        raise ValidationFailed("Write a message first.")
    conv = _conv(company, conversation)
    inbox = _inbox(company, conv.inbox)
    if not inbox.enabled:
        raise ValidationFailed("This inbox is turned off.")
    reason = _blocked_reason(company, conv.prospect)
    if reason:
        raise ValidationFailed(reason)
    window = _window(company, conv, inbox, service.utcnow())
    if not window.open:
        raise ValidationFailed(Msg.join(window.reason or "The reply window has closed.",
                                  *(("Send an approved template instead.",) if window.needs_template else ())))
    check_attachments(attachments, bool(inbox.allow_attachments))
    if attachments and inbox.channel_type not in REPLY_FILE_CHANNELS:
        raise ValidationFailed("This inbox cannot send files.")
    if reply_to:
        service.own(company, "Sales Chat Message", reply_to)
    name = _store_outgoing(company, conv, inbox, body, "Agent", actor, "Queued", attachments, reply_to)
    release_attachments(attachments)
    _enqueue_delivery(company, name)
    service._publish(company, conversation, conv.inbox, "message_created")
    return SendOutcome(message=name, status="Queued")


def record_outside(company: str, conv, inbox, text: str, external_key: str, status: str) -> str:
    """A message a person sent outside the inbox (WhatsApp app or the provider's own form), written into its conversation
    for the record. Nothing is sent, nothing is queued, the assistant is not woken; the conversation just shows it."""
    import frappe

    name = _store_outgoing(company, conv, inbox, text, "Agent", None, status, (), None)
    frappe.db.set_value("Sales Chat Message", name, {"external_id": external_key, "account_id": OUTSIDE_MARKER})
    return name


def queue_template(company: str, conv, inbox, actor: str, text: str, template: dict) -> SendOutcome:
    """A person's approved WhatsApp template (already checked by ``wa_templates``): stored with its name and values,
    queued like any reply. The rendered text is what the thread shows."""
    import frappe

    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "reply", conv.name)  # only a person with reply rights queues a template
    name = _store_outgoing(company, conv, inbox, text, "Agent", actor, "Queued", (), None)
    frappe.db.set_value("Sales Chat Message", name, "template_json", json.dumps(template))
    _enqueue_delivery(company, name)
    service.audit(company, conv.name, "template_sent", actor, service.actor_type_of(actor),
                  {"message": name, "template": str(template.get("name"))[:80]})
    service._publish(company, conv.name, conv.inbox, "message_created")
    return SendOutcome(message=name, status="Queued")


def queue_assistant_reply(company: str, conversation: str, answer: AssistantAnswer,
                          decision: SendDecision) -> SendOutcome:
    """The assistant's answer. Only an ``auto`` decision that ``agents.policy.decide`` also allows goes out unseen;
    ``draft`` waits for a person; ``handoff`` and ``block`` store nothing for the customer."""
    from reckon_sales_agent.agents import policy
    from reckon_sales_agent.conversations import service

    if decision.outcome in ("handoff", "block"):
        return SendOutcome(message="", status="Cancelled", reason="; ".join(decision.reasons)[:140] or None)
    conv = _conv(company, conversation)
    inbox = _inbox(company, conv.inbox)
    body = clean_text(answer.text)
    if not body:
        return SendOutcome(message="", status="Cancelled", reason="The answer was empty.")
    status, reason = "Pending approval", None
    if decision.outcome == "auto":
        verdict = policy.decide("answer_routine_question", policy_context(company, conv.prospect))
        if verdict.allowed and not _blocked_reason(company, conv.prospect) and _window(
                company, conv, inbox, service.utcnow()).open:
            status = "Queued"
        else:
            reason = verdict.reason
    name = _store_outgoing(company, conv, inbox, body, "Assistant", None, status, (), None, answer.answer_id)
    service.audit(company, conversation, "assistant_reply", "assistant", "Assistant",
                  {"message": name, "status": status, "answer": answer.answer_id})
    if status == "Queued":
        _enqueue_delivery(company, name)
    service._publish(company, conversation, conv.inbox, "message_created")
    return SendOutcome(message=name, status=status, reason=reason)


def send_template(company: str, conversation: str, actor: str, canned_name: str, canned_module) -> SendOutcome | None:
    """A rule's Company-approved template message: allowed by policy it is queued, otherwise it waits as a draft."""
    import frappe

    from reckon_sales_agent.agents import policy
    from reckon_sales_agent.conversations import service

    row = frappe.db.get_value("Conv Canned Response", {"name": canned_name, "company": company, "scope": "Company"},
                              ["body_text"], as_dict=True)
    if not row:
        raise ValidationFailed("That quick reply is not available to rules.")
    conv = _conv(company, conversation)
    inbox = _inbox(company, conv.inbox)
    name_of_contact = frappe.db.get_value("Sales Prospect", conv.prospect, "business_name") if conv.prospect else ""
    text = canned_module.render_template(row.body_text or "", {"contact.name": name_of_contact or "",
                                                               "conversation.id": conversation, "agent.name": ""})
    verdict = policy.decide("answer_routine_question", policy_context(company, conv.prospect))
    if verdict.outcome == policy.BLOCKED or _blocked_reason(company, conv.prospect):
        service.audit(company, conversation, "rule_message_blocked", actor, "Rule", {"reason": verdict.reason[:100]})
        add_activity(company, conversation, "A message from a rule was not sent: the contact cannot be messaged.")
        return None
    window_open = _window(company, conv, inbox, service.utcnow()).open
    status = "Queued" if verdict.allowed and window_open else "Pending approval"
    name = _store_outgoing(company, conv, inbox, clean_text(text), "Rule", None, status, (), None)
    if status == "Queued":
        _enqueue_delivery(company, name)
    return SendOutcome(message=name, status=status)


def _message(company: str, message: str):
    from reckon_sales_agent.conversations import service

    return service.own(company, "Sales Chat Message", message,
                       ["name", "conversation", "message_type", "delivery_status", "body_text", "text", "sender_type",
                        "attachments_json", "reply_to_message", "private", "external_id", "channel"])


def approve_draft(company: str, message: str, actor: str, edited_text: str | None = None) -> SendOutcome:
    """A person approves (and may edit) a draft. The approval is the person's click, never a score."""
    import frappe

    from reckon_sales_agent.conversations import service

    if not service._is_person(actor):
        raise PermissionDenied("Only a person can approve a draft.")
    msg = _message(company, message)
    service.authorize(company, actor, "reply", msg.conversation)
    if msg.delivery_status not in ("Pending approval", "Draft"):
        raise ValidationFailed("This message is not waiting for approval.")
    conv = _conv(company, msg.conversation)
    inbox = _inbox(company, conv.inbox)
    reason = _blocked_reason(company, conv.prospect)
    if reason:
        raise ValidationFailed(reason)
    window = _window(company, conv, inbox, service.utcnow())
    if not window.open:
        raise ValidationFailed(window.reason or "The reply window has closed.")
    updates = {"delivery_status": "Queued", "sender_user": actor}
    if edited_text is not None:
        body = clean_text(edited_text)
        if not body:
            raise ValidationFailed("The message cannot be empty.")
        updates.update({"body_text": body, "text": body})
    frappe.db.set_value("Sales Chat Message", message, updates)
    service.audit(company, msg.conversation, "draft_approved", actor, "User",
                  {"message": message, "edited": edited_text is not None})
    _enqueue_delivery(company, message)
    return SendOutcome(message=message, status="Queued")


def edit_draft(company: str, message: str, actor: str, text: str) -> SendOutcome:
    import frappe

    from reckon_sales_agent.conversations import service

    msg = _message(company, message)
    service.authorize(company, actor, "reply", msg.conversation)
    if msg.delivery_status not in ("Pending approval", "Draft"):
        raise ValidationFailed("This message is not waiting for approval.")
    body = clean_text(text)
    if not body:
        raise ValidationFailed("The message cannot be empty.")
    frappe.db.set_value("Sales Chat Message", message, {"body_text": body, "text": body})
    return SendOutcome(message=message, status=msg.delivery_status)


def discard_draft(company: str, message: str, actor: str) -> None:
    import frappe

    from reckon_sales_agent.conversations import service

    msg = _message(company, message)
    service.authorize(company, actor, "reply", msg.conversation)
    if msg.delivery_status not in ("Pending approval", "Draft"):
        raise ValidationFailed("This message is not waiting for approval.")
    frappe.db.set_value("Sales Chat Message", message, "delivery_status", "Cancelled")
    service.audit(company, msg.conversation, "draft_discarded", actor, "User", {"message": message})


def retry_delivery(company: str, message: str, actor: str) -> SendOutcome:
    import frappe

    from reckon_sales_agent.conversations import service

    msg = _message(company, message)
    service.authorize(company, actor, "reply", msg.conversation)
    if msg.delivery_status != "Failed":
        raise ValidationFailed("Only a message that failed can be sent again.")
    frappe.db.set_value("Sales Chat Message", message, {"delivery_status": "Queued", "delivery_error": None})
    _enqueue_delivery(company, message)
    return SendOutcome(message=message, status="Queued")


SENDING_STALE = timedelta(minutes=5)
UNCONFIRMED = "We could not confirm this message was sent. Check the channel before sending it again."


def _resolve_sending(message: str) -> SendResult:
    """A row found "Sending": still fresh means another worker has it; older than 5 minutes means we cannot know."""
    import frappe

    from reckon_sales_agent.conversations import service

    since = service.as_utc(frappe.db.get_value("Sales Chat Message", message, "modified"))
    if since is not None and service.utcnow() - since < SENDING_STALE:
        return SendResult(ok=False, external_id=None, error="This message is being sent.")
    return _fail(message, UNCONFIRMED)


def _fail(message: str, reason: str) -> SendResult:
    import frappe

    frappe.db.set_value("Sales Chat Message", message, {"delivery_status": "Failed", "delivery_error": reason[:140]})
    return SendResult(ok=False, external_id=None, error=reason[:140], retryable=False)


def template_of(message: str) -> dict | None:
    """The approved WhatsApp template (name and values) a message was queued with, or None for plain text."""
    import frappe

    try:
        raw = frappe.db.get_value("Sales Chat Message", message, "template_json")
        data = json.loads(raw) if raw else None
    except Exception:
        return None
    return data if isinstance(data, dict) and data.get("name") else None


def deliver(company: str, message: str) -> SendResult:
    """Background job: send one queued message through its channel adapter. Safe to run twice (no double send)."""
    import frappe

    from reckon_sales_agent.conversations import csat, intake, service

    frappe.db.get_value("Sales Chat Message", message, "name", for_update=True)  # one worker at a time per message
    msg = _message(company, message)
    if msg.delivery_status in ("Sent", "Delivered", "Read"):
        return SendResult(ok=True, external_id=msg.external_id, error=None)
    if msg.delivery_status == "Sending":  # a worker started this and never wrote the outcome: do not send it again
        return _resolve_sending(message)
    if msg.delivery_status != "Queued" or msg.message_type != "Outgoing" or msg.private:
        return SendResult(ok=False, external_id=None, error="This message is not waiting to be sent.")
    conv = _conv(company, msg.conversation)
    inbox = _inbox(company, conv.inbox)
    reason = _blocked_reason(company, conv.prospect)
    if reason:
        return _fail(message, reason)
    text = msg.body_text or msg.text or ""
    # A satisfaction survey is an automatic message too (sender "System", queued by csat.request): the kill switch can be
    # turned on between queueing and sending, so it is re-checked here like for the assistant and the rules.
    automatic = msg.sender_type in ("Assistant", "Rule") or RATE_LINK_MARKER in text
    if automatic and policy_context(company, conv.prospect)["kill_switch"]:
        return _fail(message, "Automatic messages are paused by the Company's kill switch.")
    if RATE_LINK_MARKER in text:
        link = csat.link_for_message(company, message)
        if not link:
            return _fail(message, "The survey link expired.")
        text = text.replace(RATE_LINK_MARKER, link)
    reply_to = None
    if msg.reply_to_message:
        reply_to = frappe.db.get_value("Sales Chat Message", msg.reply_to_message, "external_id")
    outbound = OutboundMessage(message=message, conversation=msg.conversation, text=text,
                               attachments=attachments_from(msg.attachments_json), reply_to_external_id=reply_to)
    template = template_of(message) if inbox.channel_type == "WhatsApp" else None
    if template:  # an approved WhatsApp template: the provider gets its name and values, not free text
        from reckon_sales_agent.conversations.channels.whatsapp import TemplateOutbound

        outbound = TemplateOutbound(message=message, conversation=msg.conversation, text=text, attachments=(),
                                    reply_to_external_id=None, template=template["name"],
                                    template_params=tuple(str(v) for v in template.get("params") or ()),
                                    template_language=str(template.get("language") or "en"))
    # Written before the channel is called (and committed), so a worker killed after the send can never send it twice.
    frappe.db.set_value("Sales Chat Message", message, "delivery_status", "Sending")
    frappe.db.commit()
    adapter = _adapter(inbox.channel_type)
    extra = {"idempotency_key": message} if "idempotency_key" in inspect.signature(adapter.send).parameters else {}
    try:
        # With the inbox's settings (the connected Messenger / Instagram / email account): an empty reference made every
        # Meta reply fail with "Connect your Messenger account first".
        try:
            from reckon_sales_agent.conversations.channels import base as _base

            ref = _base.load_inbox_ref(company, inbox.name)
        except ChannelError:
            ref = InboxRef(company=company, name=inbox.name, channel_type=inbox.channel_type)
        result = adapter.send(ref, outbound, **extra)
    except ChannelError as exc:
        return _fail(message, exc.message_for_user)
    except Exception:  # never leak internals; the message stays so the person can retry
        frappe.log_error(title="Sending a conversation message failed", message=f"message {message}")
        return _fail(message, "The message could not be sent. Try again in a moment.")
    except BaseException:  # the process is going away before the channel answered: nothing was confirmed sent
        frappe.db.set_value("Sales Chat Message", message, "delivery_status", "Queued")
        raise
    if not result.ok:
        return _fail(message, result.error or "The channel did not accept the message.")
    updates = {"delivery_status": "Sent", "delivery_error": None}
    if result.external_id:
        updates["external_id"] = intake.idem_key(company, inbox.channel_type, result.external_id)
    frappe.db.set_value("Sales Chat Message", message, updates)
    service._publish(company, msg.conversation, conv.inbox, "message_created")
    return result


# --------------------------------------------------------------------------- files in a reply (Drive is the only store)


def _cache_put(key: str, value: dict, seconds: int) -> None:
    import frappe

    frappe.cache.set_value(key, json.dumps(value), expires_in_sec=seconds)


def _cache_get(key: str) -> dict | None:
    import frappe

    raw = frappe.cache.get_value(key)
    if not raw:
        return None
    try:
        value = json.loads(raw if isinstance(raw, str) else raw.decode("utf-8"))
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, dict) else None


def _cache_drop(key: str) -> None:
    import frappe

    frappe.cache.delete_value(key)


def _drive_upload(company: str, name: str, mime: str, data: bytes) -> AttachmentRef:
    import importlib

    return importlib.import_module("reckon_sales_agent.storage.service").upload_inbound_attachment(company, name, mime, data)


def read_file(company: str, drive_file_id: str) -> bytes:
    """The bytes of one of the Company's Drive files, for a download (never kept on this server)."""
    import importlib

    adapters = importlib.import_module("reckon_sales_agent.storage.frappe_adapters")
    chunks, total = [], 0
    for chunk in adapters.build_service().open_stream(company, drive_file_id):
        total += len(chunk)
        if total > MAX_ATTACHMENT_BYTES:
            raise ValidationFailed("This file is too large to open here.")
        chunks.append(chunk)
    return b"".join(chunks)


def request_upload(company: str, conversation: str, actor: str, name: str, mime: str, size: int) -> dict:
    """Step 1: the person says which file they want to attach; the server checks and hands out a one-use token."""
    import secrets

    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "reply", conversation)
    conv = _conv(company, conversation)
    inbox = _inbox(company, conv.inbox)
    mime = str(mime or "").split(";")[0].strip().lower()
    if not inbox.allow_attachments or inbox.channel_type not in REPLY_FILE_CHANNELS:
        raise ValidationFailed("This inbox cannot send files.")
    if mime not in FILE_TYPES:
        raise ValidationFailed("This kind of file cannot be sent. Use a picture, a PDF, a text, Word or Excel file, or a voice note.")
    size = int(size or 0)
    if size <= 0 or size > REPLY_FILE_MAX:
        raise ValidationFailed("A file is empty or larger than 10 MB.")
    token = secrets.token_urlsafe(18)
    _cache_put(_UPLOAD_KEY + token, {"company": company, "conversation": conversation, "user": actor,
                                     "name": clean_file_name(name), "mime": mime, "size": size, "state": "wait"},
               UPLOAD_SECONDS)
    return {"upload": token, "max_bytes": REPLY_FILE_MAX}


def _own_upload(company: str, conversation: str, actor: str, token: str) -> dict:
    record = _cache_get(_UPLOAD_KEY + str(token or ""))
    if not record or (record.get("company"), record.get("conversation"), record.get("user")) != (company, conversation, actor):
        raise ValidationFailed("This upload has expired. Please attach the file again.")
    return record


def store_upload(company: str, conversation: str, actor: str, token: str, data: bytes) -> dict:
    """Step 2: the bytes arrive; they must match what was announced and look like the announced type. They go straight to
    the Company's Google Drive; nothing is kept on this server."""
    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "reply", conversation)
    record = _own_upload(company, conversation, actor, token)
    if record["state"] != "wait":
        raise ValidationFailed("This file was already uploaded.")
    if len(data) != record["size"] or len(data) > REPLY_FILE_MAX:
        raise ValidationFailed("The file does not match what was announced. Please attach it again.")
    if not file_type_ok(record["mime"], data[:16]):
        raise ValidationFailed("This file is not the kind it says it is, so it was not sent.")
    ref = _drive_upload(company, record["name"], record["mime"], data)
    entry = {"drive_file_id": ref.drive_file_id, "name": ref.name, "mime": ref.mime, "size": ref.size,
             "scan_state": ref.scan_state}
    _cache_put(_UPLOAD_KEY + token, {**record, "state": "done", "ref": entry}, UPLOAD_SECONDS)
    _cache_put(_FILE_KEY + ref.drive_file_id, {"company": company, "conversation": conversation, "user": actor, **entry},
               FILE_SECONDS)
    return entry


def confirm_upload(company: str, conversation: str, actor: str, token: str) -> dict:
    """Step 3: the file is in Drive; the screen gets the reference it will send with the reply."""
    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "reply", conversation)
    record = _own_upload(company, conversation, actor, token)
    if record["state"] != "done" or not record.get("ref"):
        raise ValidationFailed("The file did not arrive. Please attach it again.")
    _cache_drop(_UPLOAD_KEY + token)
    return record["ref"]


def verified_attachments(company: str, conversation: str, actor: str, refs) -> tuple[AttachmentRef, ...]:
    """The references the screen sends back are checked against what the server stored; the name, type and size the
    browser repeats are never trusted."""
    out: list[AttachmentRef] = []
    for item in refs or []:
        file_id = str((item or {}).get("drive_file_id") or "") if isinstance(item, dict) else ""
        record = _cache_get(_FILE_KEY + file_id) if file_id else None
        if not record or (record.get("company"), record.get("conversation"), record.get("user")) != (
                company, conversation, actor):
            raise ValidationFailed("A file is no longer available. Please attach it again.")
        out.append(AttachmentRef(drive_file_id=file_id, name=record["name"], mime=record["mime"], size=int(record["size"]),
                                 scan_state=record.get("scan_state") or "Skipped"))
    return tuple(out)


def release_attachments(attachments: tuple[AttachmentRef, ...]) -> None:
    for item in attachments:
        _cache_drop(_FILE_KEY + item.drive_file_id)
