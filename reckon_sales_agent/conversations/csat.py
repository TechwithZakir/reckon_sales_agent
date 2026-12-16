"""Customer satisfaction survey: one-use hashed token, expiry, window and consent rules. Owner: CA1.

The token is shown once (inside the survey message at delivery time) and stored only as a SHA-256 hash. ``submit`` is
callable by a guest, answers with a single yes/no (never says why), and accepts one answer per survey.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from reckon_sales_agent.conversations import service

EXPIRES = timedelta(days=7)
LINK_CACHE_SECONDS = 3600
WINDOW_HOURS = {"WhatsApp": 24, "Messenger": 24, "Instagram": 24}


def hash_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(24)


def skip_reason(csat_enabled: bool, state: str | None, consent_withdrawn: bool, suppressed: bool, blocked: bool,
                kill_switch: bool, channel: str, last_inbound_at: datetime | None, now: datetime) -> str | None:
    """Pure: why no survey should be sent (None means send it)."""
    if not csat_enabled:
        return "The survey is turned off for this inbox."
    if state in ("Requested", "Answered"):
        return "A survey was already sent."
    if consent_withdrawn:
        return "The contact withdrew consent."
    if suppressed or blocked:
        return "The contact cannot be messaged."
    if kill_switch:
        return "Automatic messages are paused."
    hours = WINDOW_HOURS.get(channel)
    if hours is not None and (last_inbound_at is None or now - last_inbound_at > timedelta(hours=hours)):
        return "The channel's reply window is closed."
    return None


def request(company: str, conversation: str) -> str | None:
    """Create the survey and queue its fixed message. Returns the Conv CSAT name, or None when it was skipped."""
    import frappe

    from reckon_sales_agent.conversations import messages

    conv = service.own(company, "Sales Conversation", conversation,
                       ["inbox", "prospect", "csat_state", "last_inbound_at", "assigned_to", "ai_mode"])
    inbox = service.own(company, "Conv Inbox", conv.inbox, ["csat_enabled", "csat_message", "channel_type"])
    ctx = messages.policy_context(company, conv.prospect)
    profile = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": conv.prospect}, "blocked")
    reason = skip_reason(bool(inbox.csat_enabled), conv.csat_state, ctx["consent"] is False, ctx["suppressed"],
                         bool(profile), ctx["kill_switch"], inbox.channel_type, service.as_utc(conv.last_inbound_at),
                         service.utcnow())
    if reason:
        if conv.csat_state in (None, "", "None") and inbox.csat_enabled:
            frappe.db.set_value("Sales Conversation", conversation, "csat_state", "Skipped", update_modified=False)
        service.audit(company, conversation, "csat_skipped", None, "System", {"reason": reason})
        return None
    token = new_token()
    now = service.utcnow()
    row = frappe.get_doc({"doctype": "Conv CSAT", "company": company, "conversation": conversation,
                          "prospect": conv.prospect, "token_hash": hash_token(token),
                          "requested_at": service.to_site(now), "expires_at": service.to_site(now + EXPIRES),
                          "agent": conv.assigned_to}).insert(ignore_permissions=True)
    text = (inbox.csat_message or "How did we do? Please tell us here:").strip()[:500]
    if messages.RATE_LINK_MARKER not in text:
        text = f"{text} {messages.RATE_LINK_MARKER}"
    from reckon_sales_agent.conversations.types import AssistantAnswer, SendDecision

    outcome = messages.queue_assistant_reply(
        company, conversation, AssistantAnswer("", text, (), SendDecision("auto", ("survey",)), "en", None),
        SendDecision("auto", ("survey",)))
    if outcome.status != "Queued":  # the policy kept it back: no survey now
        frappe.delete_doc("Conv CSAT", row.name, force=True, ignore_permissions=True)
        return None
    frappe.db.set_value("Sales Chat Message", outcome.message, "sender_type", "System")
    frappe.cache.set_value(f"rsa_conv_rate:{outcome.message}", token, expires_in_sec=LINK_CACHE_SECONDS)
    frappe.db.set_value("Sales Conversation", conversation, "csat_state", "Requested", update_modified=False)
    service.audit(company, conversation, "csat_requested", None, "System", {"survey": row.name})
    return row.name


def link_for_message(company: str, message: str) -> str | None:
    """The one-use link for a survey message at delivery time (None once it expired from the short cache)."""
    import frappe

    service.own(company, "Sales Chat Message", message)
    token = frappe.cache.get_value(f"rsa_conv_rate:{message}")
    if not token:
        return None
    return f"{frappe.utils.get_url().rstrip('/')}/rate/{token}"


def link_is_open(answered_at, expires_at, now) -> bool:
    """A rating link can still be used: not answered yet and not expired (pure; ``None`` expiry means unknown = closed)."""
    if answered_at or expires_at is None:
        return False
    return service.as_utc(expires_at) >= service.as_utc(now)


def link_open_for_token(token: str) -> bool:
    """For the rating page on load: is this link still usable? Reads only; the same False for unknown, used, expired."""
    import frappe

    if not token or len(str(token)) > 200:
        return False
    row = frappe.db.get_value("Conv CSAT", {"token_hash": hash_token(token)}, ["answered_at", "expires_at"], as_dict=True)
    return bool(row) and link_is_open(row.answered_at, row.expires_at, service.utcnow())


def submit(token: str, rating: int, comment: str | None) -> bool:
    """Record one answer. False for every problem (unknown, expired, answered, bad rating): the caller cannot tell which."""
    import frappe

    from reckon_sales_agent.conversations import messages

    try:
        rating = int(rating)
    except (TypeError, ValueError):
        return False
    if not 1 <= rating <= 5 or not token or len(str(token)) > 200:
        return False
    digest = hash_token(token)
    name = frappe.db.get_value("Conv CSAT", {"token_hash": digest}, "name", for_update=True)
    if not name:
        return False
    row = frappe.db.get_value("Conv CSAT", name, ["token_hash", "expires_at", "answered_at", "company", "conversation"],
                              as_dict=True)
    if not hmac.compare_digest(str(row.token_hash), digest) or row.answered_at:
        return False
    if service.as_utc(row.expires_at) < service.utcnow():
        return False
    note = messages.clean_text(comment or "", 1000) or None
    frappe.db.set_value("Conv CSAT", name, {"rating": rating, "comment": note,
                                            "answered_at": service.to_site(service.utcnow())})
    frappe.db.set_value("Sales Conversation", row.conversation, "csat_state", "Answered", update_modified=False)
    service.audit(row.company, row.conversation, "csat_answered", None, "Visitor", {"rating": rating})
    return True
