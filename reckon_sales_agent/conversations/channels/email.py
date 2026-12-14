"""Email channel: any mail to an Email inbox's mailbox becomes a conversation (design 8.1). Owner: CA3.

Inbound rides on Frappe's own mail pull: ``Communication.after_insert`` reaches ``agents.email_threads.file_email``, which
now asks ``route_inbound`` first. Threading is by headers (``In-Reply-To``, then ``References``), then by normalised
subject within the same sender, then a new thread rooted at the message's own id. HTML is passed raw and sanitised by
intake; attachments are moved to the Company's Drive and the Frappe File copy is removed (design 15). Outbound goes
through the Company's own Email Account, with ``In-Reply-To`` set so the customer's mail client threads the reply.

Parsing and threading are pure (lookups are passed in); only ``route_inbound`` and the helpers named ``_frappe`` touch the site.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime, timezone

from reckon_sales_agent.conversations.errors import ChannelError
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

MAX_HTML = 200_000
MAX_TEXT = 10_000
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 10
_MSGID = re.compile(r"<([^<>\s]{1,300})>")
_PREFIX = re.compile(r"^\s*((re|fw|fwd|aw|sv|vs|antw|ref|উত্তর|ফরওয়ার্ড)\s*(\[\d+\])?\s*:\s*)+", re.I)
_ROBOT = re.compile(r"^(mailer-daemon|postmaster|no-?reply|do-?not-?reply|bounce[sd]?|notifications?)[+@]", re.I)
_ADDRESS = re.compile(r"[\w.+\-']+@[\w\-]+(?:\.[\w\-]+)+")


def html_to_text(value: str) -> str:
    """Mail HTML as plain text (same rules as ``providers.channels.html_to_text``, kept here so this module is pure)."""
    import html as _html

    text = re.sub(r"<(script|style)\b.*?</\1\s*>", "", value or "", flags=re.I | re.S)
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", _html.unescape(text)).strip()


def normalise_subject(subject: str) -> str:
    """Subject without Re:/Fwd: prefixes, single spaces, case-folded: the key for subject threading."""
    text = _PREFIX.sub("", subject or "")
    return " ".join(text.split()).casefold()[:200]


def message_ids(header: str | None) -> list[str]:
    """Message ids from an In-Reply-To or References header, in order, without angle brackets."""
    return _MSGID.findall(header or "")[:30]


def addresses(value: str | None) -> list[str]:
    """Lower-case email addresses in a header value (names and quotes ignored)."""
    return [a.lower() for a in _ADDRESS.findall(value or "")][:50]


def thread_root(message_id: str, in_reply_to: str | None, references: str | None, subject: str, sender: str,
                known_thread: Callable[[str], str | None], subject_thread: Callable[[str, str], str | None]) -> str:
    """The thread key (a Message-ID) for one email: by In-Reply-To, then References (newest first), then subject + sender,
    else the email itself starts a thread. ``known_thread(id)`` returns the thread of an id we have stored."""
    candidates = message_ids(in_reply_to) + list(reversed(message_ids(references)))
    for candidate in candidates:
        found = known_thread(candidate)
        if found:
            return found
    refs = message_ids(references)
    if refs:
        return refs[0]  # the thread's first message, even though we never saw it
    if candidates:
        return candidates[0]
    found = subject_thread(normalise_subject(subject), sender)
    return found or message_id


def is_robot(sender: str) -> bool:
    return bool(_ROBOT.match(sender or ""))


def verified_sender(authentication_results: str | None) -> bool:
    """True only when the receiving server recorded an SPF or DKIM pass (Frappe does not keep this header by default)."""
    text = (authentication_results or "").lower()
    return bool(re.search(r"\b(spf|dkim)=pass\b", text)) and not re.search(r"\b(spf|dkim)=(fail|softfail)\b", text)


def parse_communication(comm: dict, inbox: InboxRef, known_thread: Callable[[str], str | None],
                        subject_thread: Callable[[str, str], str | None], html_to_text: Callable[[str], str],
                        attachments: tuple[AttachmentRef, ...] = (), dropped: int = 0) -> InboundMessage | None:
    """One received Communication (as a dict) as an ``InboundMessage``; None for mail that is not a customer's
    (bounces, no-reply robots, our own address)."""
    sender_list = addresses(comm.get("sender"))
    sender = sender_list[0] if sender_list else ""
    if not sender or is_robot(sender) or sender == str(inbox.settings.get("mailbox") or "").lower():
        return None
    message_id = (str(comm.get("message_id") or "").strip().strip("<>")) or str(comm.get("name") or "")
    if not message_id:
        raise ChannelError("The email has no id.")
    html = str(comm.get("content") or "")
    text = html_to_text(html).strip() or str(comm.get("subject") or "")
    subject = str(comm.get("subject") or "")
    root = thread_root(message_id, comm.get("in_reply_to_message_id"), comm.get("references"), subject, sender,
                       known_thread, subject_thread)
    moment = comm.get("communication_date") or comm.get("creation")
    if isinstance(moment, str):
        try:
            moment = datetime.fromisoformat(moment)
        except ValueError:
            moment = None
    at = moment if isinstance(moment, datetime) else datetime.now(timezone.utc)
    meta = {"subject": subject[:200]}
    if dropped:
        meta["attachments_dropped"] = dropped
    return InboundMessage(
        channel="Email", inbox=inbox.name, external_id=f"email:{message_id}"[:140], thread_ref=root[:140],
        sender_ref=sender, sender_name=(str(comm.get("sender_full_name") or "").strip()[:80] or None),
        sender_email=sender, sender_phone=None, text=text[:MAX_TEXT], html=html[:MAX_HTML] or None, at=at,
        attachments=attachments, verified_identity=verified_sender(comm.get("authentication_results")), meta=meta)


def build_send_args(inbox_address: str, to: str, text: str, subject: str, in_reply_to: str | None,
                    sender_name: str | None) -> dict:
    """Arguments for Frappe's mail ``make``: plain text only (escaped), threaded with In-Reply-To when we know it."""
    import html as _html

    if not addresses(to):
        raise ChannelError("We do not have an email address for this customer.")
    body = "<div>" + "<br>".join(_html.escape(line) for line in text.split("\n")) + "</div>"
    args = {"content": body, "subject": subject[:200] or "Re: your message", "recipients": addresses(to)[0],
            "sender": inbox_address, "sender_full_name": sender_name or "", "send_email": True,
            "communication_medium": "Email"}
    if in_reply_to:
        args["in_reply_to"] = in_reply_to
    return args


class EmailAdapter:
    channel_type: ChannelType = "Email"
    capabilities = ChannelCapabilities(attachments=True, reply_window_hours=None, templates=False, typing=False,
                                       read_receipts=False)

    def __init__(self, mailer: Callable[[dict], str | None] | None = None, context: Callable[..., dict] | None = None,
                 clock: Callable[[], datetime] | None = None):
        self._mailer = mailer or _frappe_make
        self._context = context
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool:
        """Mail arrives from Frappe's own mailbox pull, not from the internet: only our hook's JSON copy is accepted."""
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        return isinstance(data, dict) and data.get("source") == "frappe_mail"

    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]:
        if not self.verify_inbound(request, inbox):
            raise ChannelError("The email could not be read.")
        data = json.loads(request.body.decode("utf-8"))
        known = data.get("known_threads") if isinstance(data.get("known_threads"), dict) else {}
        subjects = data.get("subject_threads") if isinstance(data.get("subject_threads"), dict) else {}
        parsed = parse_communication(data.get("communication") or {}, inbox, lambda i: known.get(i),
                                     lambda subject, sender: subjects.get(f"{sender}|{subject}"), html_to_text)
        return [parsed] if parsed else []

    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult:
        from reckon_sales_agent.conversations.channels.base import recipient_context

        ctx = (self._context or recipient_context)(message)
        mailbox = str(inbox.settings.get("mailbox") or "")
        if not mailbox:
            return SendResult(ok=False, external_id=None, retryable=False,
                              error="Set up the mailbox for this inbox (Email settings) before replying.")
        try:
            in_reply_to, subject = (ctx.get("in_reply_to"), ctx.get("subject")) if "in_reply_to" in ctx \
                else _reply_info(message.reply_to_external_id)
            args = build_send_args(mailbox, ctx.get("email") or "", message.text, str(subject or ""), in_reply_to,
                                   inbox.settings.get("title"))
            args["conversation"] = message.conversation
            external = self._mailer(args)
        except ChannelError as exc:
            return SendResult(ok=False, external_id=None, error=exc.message_for_user, retryable=False)
        return SendResult(ok=True, external_id=external, error=None)

    def health(self, inbox: InboxRef) -> ChannelHealth:
        now = self._clock()
        if not inbox.settings.get("email_account"):
            return ChannelHealth(False, "Choose the email account for this inbox.", now)
        if not inbox.settings.get("mailbox"):
            return ChannelHealth(False, "This email account cannot send yet. Check its outgoing settings.", now)
        return ChannelHealth(True, "Email is connected. New mail to this address opens a conversation.", now)

    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow:
        return ReplyWindow(open=True, reason=None, needs_template=False)


# --------------------------------------------------------------------------- Frappe side (the hook and the mailer)


def _reply_info(external_id: str | None) -> tuple[str | None, str]:
    """(Communication name, "Re: subject") for the mail being answered, so the customer's mail client threads the reply."""
    import frappe

    message_id = (external_id or "").removeprefix("email:")
    row = frappe.db.get_value("Communication", {"message_id": ["in", [message_id, f"<{message_id}>"]]},
                              ["name", "subject"], as_dict=True) if message_id else None
    if not row:
        return None, ""
    subject = row.subject or ""
    return row.name, subject if re.match(r"^\s*re\s*:", subject, re.I) else f"Re: {subject}"


def _frappe_make(args: dict) -> str | None:
    import frappe
    from frappe.core.doctype.communication.email import make

    result = make(doctype="Sales Conversation", name=args.pop("conversation", None) or "", **args)
    return frappe.db.get_value("Communication", (result or {}).get("name"), "message_id")


def _email_inboxes() -> list[dict]:
    import frappe

    rows = frappe.get_all("Conv Inbox", filters={"channel_type": "Email", "enabled": 1, "email_account": ["is", "set"]},
                          fields=["name", "company", "email_account", "title"], limit=500)
    for row in rows:
        row["mailbox"] = (frappe.db.get_value("Email Account", row["email_account"], "email_id") or "").lower()
    return [r for r in rows if r["mailbox"]]


def find_inbox(recipient_values: list[str]) -> dict | None:
    """The one Email inbox whose mailbox is among the recipients; None when none or more than one Company matches."""
    wanted = {a for value in recipient_values for a in addresses(value)}
    matches = [r for r in _email_inboxes() if r["mailbox"] in wanted]
    if len({m["company"] for m in matches}) != 1:
        return None
    return matches[0]


def route_inbound(doc) -> bool:
    """Called first by ``agents.email_threads.file_email``. True when Conversations took the mail (the legacy lead-thread
    path must then stand down); False when no Email inbox matches or the intake service is not available yet."""
    import frappe

    inbox_row = find_inbox([doc.get("recipients") or "", doc.get("cc") or ""])
    if not inbox_row:
        return False
    if doc.get("sent_or_received") != "Received":
        return True  # our own sent mail is already stored by the reply that sent it
    from reckon_sales_agent.conversations import intake

    company = inbox_row["company"]
    inbox = InboxRef(company=company, name=inbox_row["name"], channel_type="Email",
                     settings={"mailbox": inbox_row["mailbox"], "email_account": inbox_row["email_account"],
                               "title": inbox_row["title"]})
    comm = {k: doc.get(k) for k in ("name", "message_id", "subject", "content", "sender", "sender_full_name",
                                    "communication_date", "creation", "references")}
    reply_to = doc.get("in_reply_to")
    if reply_to:
        comm["in_reply_to_message_id"] = frappe.db.get_value("Communication", reply_to, "message_id")
    files, dropped = move_attachments(company, doc.name)

    def known_thread(message_id: str) -> str | None:
        return _thread_of(company, message_id)

    def subject_thread(subject: str, sender: str) -> str | None:
        return _subject_thread(company, inbox.name, subject, sender)

    parsed = parse_communication(comm, inbox, known_thread, subject_thread, html_to_text, files, dropped)
    if parsed is None:
        return True  # a bounce or robot: nothing to open, and not for the legacy path either
    try:
        intake.receive_message(company, parsed)
    except NotImplementedError:
        return False  # the core desk is not installed yet: keep the old behaviour
    return True


def _thread_of(company: str, message_id: str) -> str | None:
    import frappe

    conversation = frappe.db.get_value("Sales Chat Message", {"company": company, "external_id": f"email:{message_id}"[:140]},
                                       "conversation")
    return conversation and frappe.db.get_value("Sales Conversation", conversation, "source_channel_ref")


def _subject_thread(company: str, inbox: str, subject: str, sender: str) -> str | None:
    """Open conversation of this inbox from this sender whose first subject matches (last 14 days)."""
    import frappe
    from frappe.utils import add_days, now_datetime

    if not subject:
        return None
    rows = frappe.get_all("Sales Conversation", filters={"company": company, "inbox": inbox, "status": ["!=", "Resolved"],
                                                         "last_activity_at": [">", add_days(now_datetime(), -14)]},
                          fields=["name", "source_channel_ref", "last_message_preview"], order_by="last_activity_at desc",
                          limit=50)
    for row in rows:
        first = frappe.db.get_value("Sales Chat Message", {"conversation": row.name, "message_type": "Incoming"},
                                    ["contact_id"], order_by="creation asc")
        if first and str(first).lower() == sender and subject == normalise_subject(row.get("last_message_preview") or ""):
            return row.source_channel_ref
    return None


def move_attachments(company: str, communication: str) -> tuple[tuple[AttachmentRef, ...], int]:
    """Move a mail's attachments into the Company's Drive and delete the Frappe File copies. ``(refs, dropped)``.

    If Drive is not connected or a file is too large, that file is dropped (and counted so the thread can say so): customer
    media is never kept in a Frappe File.
    """
    import frappe

    from reckon_sales_agent.conversations.channels.base import drive_upload

    refs: list[AttachmentRef] = []
    dropped = 0
    names = frappe.get_all("File", filters={"attached_to_doctype": "Communication", "attached_to_name": communication},
                           pluck="name", limit=MAX_ATTACHMENTS + 20)
    for index, name in enumerate(names):
        file_doc = frappe.get_doc("File", name)
        try:
            if index >= MAX_ATTACHMENTS or (file_doc.file_size or 0) > MAX_ATTACHMENT_BYTES:
                raise ChannelError("too large")
            data = file_doc.get_content()
            data = data.encode() if isinstance(data, str) else data
            refs.append(drive_upload(company, (file_doc.file_name or "attachment")[:100],
                                     _mime(file_doc.file_name), data))
        except Exception:  # noqa: BLE001 - one bad file never loses the mail
            dropped += 1
        finally:
            frappe.delete_doc("File", name, ignore_permissions=True, force=True)
    return tuple(refs), dropped


def _mime(name: str | None) -> str:
    import mimetypes

    return mimetypes.guess_type(name or "")[0] or "application/octet-stream"
