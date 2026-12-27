"""Conversations API, core (CA1): lists, one conversation, status, assignment, labels, contacts.

Style as the other ``api_v1_*`` files: GET reads, POST writes, the Company comes from the signed-in user on the server
(no function takes one), plain sentences for every error, ``{ok, data | error}`` responses, rate limits on every call.
The functions here only translate and answer; the rules live in ``conversations.service`` and ``permissions``.
"""

from __future__ import annotations

import functools
import json
from datetime import datetime, timedelta
from typing import Any

import frappe
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError
from reckon_sales_agent.conversations import (
    assignment,
    attributes,
    i18n,
    permissions,
    realtime,
    service,
)
from reckon_sales_agent.conversations.i18n import Msg

READ_LIMIT = dict(limit=240, seconds=60)
WRITE_LIMIT = dict(limit=60, seconds=60)
MAX_PAGE = 100


# --------------------------------------------------------------------------- shared by the other api_v1_conversations_* files


def respond(fn):
    """Run ``fn`` and wrap the result; typed errors become one plain sentence (never a trace, token or record)."""
    try:
        return {"ok": True, "data": fn()}
    except PermissionDenied as exc:
        frappe.local.response["http_status_code"] = 403
        return {"ok": False, "error": i18n.shown(exc.message_for_user)}
    except SalesAgentError as exc:
        return {"ok": False, "error": i18n.shown(exc.message_for_user)}
    except frappe.PermissionError:
        frappe.local.response["http_status_code"] = 403
        return {"ok": False, "error": i18n.shown(permissions.DENIED)}
    except frappe.ValidationError as exc:
        return {"ok": False, "error": i18n.shown(str(exc)[:300] or "Please check what you entered.")}


def _company():
    """The caller's desk context (user, Company, role, teams, inboxes), read on the server from the session.

    Nothing the browser sends decides the Company; no endpoint takes one. Read once per request."""
    user = frappe.session.user
    cached = getattr(frappe.local, "conv_desk_ctx", None)
    if cached is None or cached.user != user:
        cached = permissions.user_ctx(user)
        frappe.local.conv_desk_ctx = cached
    return cached


def _require_role(action: str):
    """Decorator: the caller must be allowed ``action`` in their own Company before the endpoint runs at all.

    A second line of defence: every service call also checks the person and the conversation. A refusal is the same
    plain sentence as everywhere (HTTP 403)."""

    def decorate(fn):
        @functools.wraps(fn)
        def guarded(*args, **kwargs):
            checked = respond(lambda: permissions.assert_can(_company(), action))
            return checked if not checked["ok"] else fn(*args, **kwargs)

        return guarded

    return decorate


def parse(value: Any, default: Any = None) -> Any:
    """A JSON argument that may arrive as text (GET) or already parsed (POST)."""
    if value in (None, ""):
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            raise service.ValidationFailed("The request is not valid.") from None
    return value


def name_arg(value: Any, what: str = "conversation") -> str:
    text = str(value or "").strip()
    if not text or len(text) > 140:
        raise service.ValidationFailed(Msg("Choose a {0}.", what))
    return text


def when(value: Any, default: datetime) -> datetime:
    if value in (None, ""):
        return default
    try:
        return service.as_utc(value)
    except (ValueError, TypeError):
        raise service.ValidationFailed("That date does not look right.") from None


def row_dict(row) -> dict:
    return {"id": row.name, "number": row.display_id, "inbox": row.inbox, "channel": row.channel, "contact": row.contact,
            "contact_name": row.contact_name, "status": row.status, "priority": row.priority,
            "assigned_to": row.assigned_to, "team": row.team, "labels": list(row.labels),
            "last_activity_at": service.iso(row.last_activity_at), "preview": row.preview, "unread": row.unread,
            "sla_state": row.sla_state, "waiting_since": service.iso(row.waiting_since), "ai_mode": row.ai_mode}


# --------------------------------------------------------------------------- reads


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_conversations(filters: Any = None, tab: str = "mine", cursor: str | None = None, limit: int = 30):
    def run():
        c = _company()
        assignment.touch_presence(c.company, c.user)
        found = service.validate_filters(parse(filters, {}))
        rows, next_cursor, counts = service.list_rows(c.company, c, found, tab, cursor, min(int(limit or 30), MAX_PAGE))
        return {"rows": [row_dict(r) for r in rows], "next": next_cursor, "counts": counts}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def get_conversation(id: str):
    def run():
        c = _company()
        conv_id = name_arg(id)
        permissions.assert_can(c, "view", conv_id)
        doc = service.get(c.company, conv_id)
        labels = frappe.get_all("Conv Conversation Label", filters={"company": c.company, "conversation": conv_id},
                                pluck="label", limit=100)
        label_rows = frappe.get_all("Conv Label", filters={"company": c.company, "name": ["in", labels or [""]]},
                                    fields=["name", "title", "colour"], limit=100)
        contact = frappe.db.get_value("Sales Prospect", doc.prospect, ["business_name", "email", "phone"], as_dict=True) \
            if doc.prospect else None
        whatsapp = None
        if doc.inbox and frappe.db.get_value("Conv Inbox", doc.inbox, "channel_type") == "WhatsApp":
            from reckon_sales_agent.conversations import wa_connection
            from reckon_sales_agent.conversations.wa_numbers import account_of_inbox

            whatsapp = wa_connection.connection_info(c.company, account_of_inbox(c.company, doc.inbox))  # {state, reconnect, own}: "Reconnect WhatsApp" when reconnect
        return {"whatsapp": whatsapp, "id": doc.name, "number": doc.display_id, "title": doc.title, "inbox": doc.inbox, "status": doc.status,
                "priority": doc.priority or "None", "assigned_to": doc.assigned_to, "team": doc.team,
                "snoozed_until": service.iso(doc.snoozed_until), "ai_mode": doc.ai_mode, "handoff_reason": doc.handoff_reason,
                "labels": [dict(r) for r in label_rows], "created": service.iso(doc.creation),
                "last_activity_at": service.iso(doc.last_activity_at), "waiting_since": service.iso(doc.waiting_since),
                "first_reply_at": service.iso(doc.first_reply_at), "resolved_on": service.iso(doc.resolved_on),
                "sla": {"state": doc.sla_state or "None", "first_response_due": service.iso(doc.sla_first_response_due),
                        "resolution_due": service.iso(doc.sla_resolution_due)},
                "csat_state": doc.csat_state,
                "contact": {"id": doc.prospect, "name": contact.business_name if contact else None},
                "can": {a: permissions.can(c, a, permissions.facts_for(c.company, conv_id))
                        for a in ("reply", "note", "assign", "set_status", "set_priority", "label", "delete")}}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_messages(id: str, before: str | None = None, limit: int = 50):
    def run():
        c = _company()
        conv_id = name_arg(id)
        permissions.assert_can(c, "view", conv_id)
        limit_ = max(1, min(int(limit or 50), MAX_PAGE))
        kinds = ["Incoming", "Outgoing", "Activity"] + ([] if c.role == "viewer" else ["Note"])  # a viewer never gets notes
        filters = [["company", "=", c.company], ["conversation", "=", conv_id], ["message_type", "in", kinds]]
        if before:
            stamp, _, _name = before.partition("|")
            filters.append(["creation", "<", service.to_site(service.as_utc(stamp))])
        rows = frappe.get_all("Sales Chat Message", filters=filters, order_by="creation desc, name desc", limit=limit_ + 1,
                              fields=["name", "message_type", "sender_type", "sender_user", "body_text", "text", "body_html",
                                      "sent_at", "delivery_status", "delivery_error", "attachments_json", "mentions_json",
                                      "ai_answer", "reply_to_message", "private", "creation", "contact_name", "account_id"])
        more = len(rows) > limit_
        page = list(reversed(rows[:limit_]))
        from reckon_sales_agent.conversations import messages as msgs

        out = [{"id": r.name, "conversation": conv_id, "type": r.message_type, "sender": r.sender_type, "sender_user": r.sender_user,
                "text": r.body_text or r.text or "", "html": r.body_html if r.message_type == "Incoming" else None,
                "at": service.iso(r.sent_at or r.creation), "delivery": r.delivery_status, "error": i18n.shown(r.delivery_error),
                "attachments": [{"name": a.name, "mime": a.mime, "size": a.size, "scan_state": a.scan_state,
                                 "file": a.drive_file_id} for a in msgs.attachments_from(r.attachments_json)],
                "mentions": json.loads(r.mentions_json) if r.mentions_json else [], "ai_answer": r.ai_answer,
                "reply_to": r.reply_to_message, "private": bool(r.private),
                "outside_inbox": r.account_id == msgs.OUTSIDE_MARKER} for r in page]
        nxt = f"{service.iso(rows[limit_ - 1].creation)}|{rows[limit_ - 1].name}" if more else None
        return {"messages": out, "older": nxt}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_changes(since: str | None = None):
    def run():
        c = _company()
        events, cursor = realtime.changes_since(c.company, c, since or "")
        return {"events": [realtime.payload(e) for e in events], "cursor": cursor}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def get_counts():
    return respond(lambda: service.counts(_company().company, _company()))


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def contact_panel(id: str):
    def run():
        c = _company()
        return attributes.contact_panel(c.company, c, name_arg(id))

    return respond(run)


# --------------------------------------------------------------------------- writes


def _write(c, fn):
    """Run ``fn(c)`` for the already resolved caller ``c`` and wrap the answer."""
    return respond(lambda: fn(c) or {"done": True})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("set_status")
def set_status(id: str, status: str, until: str | None = None):
    return _write(_company(), lambda c: service.set_status(c.company, name_arg(id), status, c.user, when(until, None) if until else None))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("set_status")
def hand_back(id: str):
    return _write(_company(), lambda c: service.hand_back(c.company, name_arg(id), c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("set_priority")
def set_priority(id: str, priority: str):
    return _write(_company(), lambda c: service.set_priority(c.company, name_arg(id), priority, c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("assign")
def assign(id: str, user: str | None = None, team: str | None = None):
    return _write(_company(), lambda c: service.assign(c.company, name_arg(id), c.user, user or None, team or None))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("assign")
def unassign(id: str):
    return _write(_company(), lambda c: service.assign(c.company, name_arg(id), c.user, None, None))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("label")
def add_label(id: str, label: str):
    return _write(_company(), lambda c: service.add_label(c.company, name_arg(id), name_arg(label, "label"), c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("label")
def remove_label(id: str, label: str):
    return _write(_company(), lambda c: service.remove_label(c.company, name_arg(id), name_arg(label, "label"), c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def mark_read(id: str):
    return _write(_company(), lambda c: service.mark_read(c.company, name_arg(id), c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def mark_unread(id: str):
    return _write(_company(), lambda c: service.mark_unread(c.company, name_arg(id), c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("note")
def add_contact_note(prospect: str, note: str):
    return _write(_company(), lambda c: {"id": attributes.add_contact_note(c.company, c.user, name_arg(prospect, "contact"), note)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("label")
def set_contact_attributes(prospect: str, values: Any = None):
    return _write(_company(), lambda c: {"attributes": attributes.set_contact_attributes(
        c.company, c.user, name_arg(prospect, "contact"), parse(values, {}))})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("set_status")
def set_contact_blocked(prospect: str, blocked: Any = True, reason: str | None = None):
    return _write(_company(), lambda c: attributes.set_blocked(c.company, c.user, name_arg(prospect, "contact"),
                                                   str(blocked).lower() in ("1", "true", "yes"), reason))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("set_status")
def set_contact_consent(prospect: str, state: str):
    """Record that the contact asked us to stop ("Withdrawn") or agreed to be contacted ("Given")."""
    return _write(_company(), lambda c: {"changed": attributes.set_consent(c.company, c.user, name_arg(prospect, "contact"),
                                                                           str(state))})


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
@_require_role("delete")
def delete_conversation(id: str):
    """(M) Soft delete: managers and admins only."""
    return _write(_company(), lambda c: service.delete(c.company, name_arg(id), c.user))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
@_require_role("erase_contact")
def merge_contacts(prospect: str, into: str):
    """(M) Join a duplicate person into the one kept; their conversations, notes and surveys move over."""
    from reckon_sales_agent.conversations import attributes

    return _write(_company(), lambda c: attributes.merge_contacts(c.company, c.user, name_arg(prospect, "contact"), name_arg(into, "contact")))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
@_require_role("erase_contact")
def erase_contact(prospect: str):
    """(M) Privacy erase of one contact's conversation data."""
    return _write(_company(), lambda c: service.erase_contact(c.company, name_arg(prospect, "contact"), c.user))


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=10, seconds=60)
@_require_role("export")
def export_contact(prospect: str):
    """(M) Everything held about one contact, for a subject request."""
    return respond(lambda: service.export_contact(_company().company, name_arg(prospect, "contact"), _company().user))


def default_range(start: Any, end: Any) -> tuple[datetime, datetime]:
    now = service.utcnow()
    return when(start, now - timedelta(days=30)), when(end, now)
