"""WhatsApp delivery receipts on Conversation messages (WA2). Owner: CA1.

The frappe_whatsapp app updates its ``WhatsApp Message`` record when Meta reports sent / delivered / read / failed. The
campaign engine only follows receipts for campaign messages; this module maps the same update onto the Conversation
``Sales Chat Message`` we sent, found by the provider message id. Rules:

* the Company comes from the WhatsApp account (one Company per account) and is part of the stored id, so another
  Company's message can never be touched;
* an update never moves a message backwards (read -> delivered is ignored) and repeating one changes nothing;
* a failure becomes a plain sentence (no Meta payload, token or number is stored), see ``failure_reason``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Rank of each state: an update only ever raises it (Failed is handled apart).
RANK = {"Draft": 0, "Pending approval": 0, "Queued": 1, "Sending": 2, "Sent": 3, "Delivered": 4, "Read": 5}
STATUS_WORDS = {"success": "Sent", "sent": "Sent", "accepted": "Sent", "delivered": "Delivered", "read": "Read",
                "failed": "Failed", "error": "Failed", "undelivered": "Failed"}

WINDOW = "The 24-hour window is closed, send a template."
NOT_ON_WHATSAPP = "The number is not on WhatsApp."
PAUSED = "WhatsApp paused sending, try later."
TEMPLATE_PROBLEM = "This template is not approved or is paused. Choose another one."
ACCOUNT_PROBLEM = "The WhatsApp number needs attention. Ask the person who set it up to reconnect it."
OPTED_OUT = "This person cannot be messaged on WhatsApp right now."
UNKNOWN = "WhatsApp could not deliver this message."
CODE_REASONS = {
    "131047": WINDOW, "131051": "WhatsApp does not accept this kind of message.", "131026": NOT_ON_WHATSAPP,
    "131021": "The number is the same as ours.", "131048": PAUSED, "130429": PAUSED, "131056": PAUSED, "80007": PAUSED,
    "131049": OPTED_OUT, "131031": ACCOUNT_PROBLEM, "131030": NOT_ON_WHATSAPP, "190": ACCOUNT_PROBLEM,
    "132000": TEMPLATE_PROBLEM, "132001": TEMPLATE_PROBLEM, "132005": TEMPLATE_PROBLEM, "132007": TEMPLATE_PROBLEM,
    "132012": TEMPLATE_PROBLEM, "132015": TEMPLATE_PROBLEM, "132016": TEMPLATE_PROBLEM,
}
REASONS = tuple(dict.fromkeys(CODE_REASONS.values())) + (UNKNOWN,)
_CODE = re.compile(r"(?<!\d)(1[3][0-2]\d{3}|80007|190)(?!\d)")


OUTSIDE_TEXT_LIMIT = 4000


@dataclass(frozen=True)
class WaUpdate:
    """What one receipt says. ``message_ids`` are the ids the send may have stored (Meta's id, then the record name)."""
    account: str | None
    message_ids: tuple[str, ...]
    state: str                  # Sent, Delivered, Read or Failed
    error_code: str | None = None
    error_title: str | None = None
    to: str | None = None            # recipient digits, for a message sent outside the inbox
    text: str | None = None
    ours: bool = True                # False: not made by us and not a campaign message


def state_from(status: object) -> str | None:
    return STATUS_WORDS.get(str(status or "").strip().lower())


def failure_reason(code: object = None, title: object = None) -> str:
    """A plain sentence for a Meta error code. The title is only used to recognise a window or a missing-number error."""
    found = str(code or "").strip()
    if found in CODE_REASONS:
        return CODE_REASONS[found]
    low = str(title or "").lower()
    if "re-engagement" in low or ("24" in low and "hour" in low):
        return WINDOW
    if "not a valid whatsapp" in low or "not on whatsapp" in low:
        return NOT_ON_WHATSAPP
    if "rate" in low and "limit" in low:
        return PAUSED
    return UNKNOWN


def next_state(current: str | None, new: str) -> str | None:
    """Pure: the state the message ends in, or None for "leave it as it is"."""
    if current == new:
        return None
    if new == "Failed":
        return "Failed" if current in (None, "", "Queued", "Sending", "Sent") else None  # never after delivered / read
    if new not in RANK or current not in RANK:
        return None  # a failed, cancelled or unknown message does not come back
    return new if RANK[new] > RANK[current] else None


def update_from_doc(doc) -> WaUpdate | None:
    """A ``WaUpdate`` from a ``WhatsApp Message`` record, or None when it is not an outgoing receipt."""
    if str(doc.get("type") or "") != "Outgoing":
        return None
    state = state_from(doc.get("status"))
    if not state:
        return None
    blob = " ".join(str(doc.get(k) or "") for k in ("error_code", "error", "errors", "response", "status_message"))[:2000]
    found = _CODE.search(blob)
    title = str(doc.get("error_title") or doc.get("error") or "")[:200]
    ids = tuple(dict.fromkeys(str(i) for i in (doc.get("message_id"), doc.get("name")) if i))
    # Campaign sends name a Sales Outreach Message; a conversation reply is marked by the sender while it is inserted.
    flags = getattr(doc, "flags", None) or {}
    ours = bool(doc.get("reference_doctype") or flags.get("rsa_own_send"))
    text = str(doc.get("message") or "").strip() or ("[template message]" if doc.get("template") else "[message]")
    return WaUpdate(doc.get("whatsapp_account"), ids, state, str(doc.get("error_code") or "") or (found.group(1) if found else None),
                    title or None, "".join(c for c in str(doc.get("to") or "") if c.isdigit()) or None,
                    text[:OUTSIDE_TEXT_LIMIT], ours)


def updates_from_payload(payload) -> list[tuple[str | None, str | None, WaUpdate]]:
    """Pure: the delivery receipts in a webhook POST, as (waba id, phone id, update). Meta sends them as
    ``changes[].value.statuses[]``: ``{id, status, errors: [{code, title}]}``. The account is filled in by the caller."""
    out = []
    entries = payload.get("entry") if isinstance(payload, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        changes = entry.get("changes") if isinstance(entry, dict) else None
        for change in changes if isinstance(changes, list) else []:
            value = change.get("value") if isinstance(change, dict) and change.get("field") in (None, "messages") else None
            if not isinstance(value, dict):
                continue
            meta = value.get("metadata") if isinstance(value.get("metadata"), dict) else {}
            for item in value.get("statuses") if isinstance(value.get("statuses"), list) else []:
                state = state_from(item.get("status")) if isinstance(item, dict) else None
                mid = str(item.get("id") or "")[:200] if isinstance(item, dict) else ""
                if not state or not mid:
                    continue
                errors = item.get("errors") if isinstance(item.get("errors"), list) else []
                first = errors[0] if errors and isinstance(errors[0], dict) else {}
                out.append((str(entry.get("id") or "") or None, str(meta.get("phone_number_id") or "") or None,
                            WaUpdate(None, (mid,), state, str(first.get("code") or "") or None,
                                     str(first.get("title") or "")[:200] or None)))
    return out


def apply(update: WaUpdate) -> bool:
    """Apply one receipt to the Conversation message. Returns whether anything changed."""
    import frappe

    from reckon_sales_agent.conversations import intake, service

    if not update.account or not update.message_ids:
        return False
    from reckon_sales_agent.conversations import wa_routing

    company = wa_routing.company_for_account(update.account)  # exactly one Company uses an account
    if not company:
        return False
    keys = [intake.idem_key(company, "WhatsApp", i) for i in update.message_ids]
    row = frappe.db.get_value("Sales Chat Message", {"company": company, "external_id": ["in", keys]},
                              ["name", "conversation", "delivery_status", "message_type"], as_dict=True)
    if not row and not update.ours:
        return _record_outside(company, update, keys)
    if not row or row.message_type != "Outgoing":
        return False
    target = next_state(row.delivery_status, update.state)
    if not target:
        return False
    values = {"delivery_status": target}
    if target == "Failed":
        values["delivery_error"] = failure_reason(update.error_code, update.error_title)[:140]
    else:
        values["delivery_error"] = None
    frappe.db.set_value("Sales Chat Message", row.name, values)
    if target == "Failed":
        service.audit(company, row.conversation, "whatsapp_failed", None, "System",
                      {"message": row.name, "code": str(update.error_code or "")[:10]})
    inbox = frappe.db.get_value("Sales Conversation", row.conversation, "inbox")
    service._publish(company, row.conversation, inbox, "message_created")
    return True


def _record_outside(company: str, update: WaUpdate, keys: list[str]) -> bool:
    """An outgoing message made outside the inbox: record it in the conversation of that phone number, once.
    No match, no record. Never sends, queues or wakes the assistant."""
    import frappe

    from reckon_sales_agent.conversations import messages

    if not update.to or update.state == "Failed":
        return False
    digits = update.to
    conv = frappe.db.get_value(
        "Sales Conversation", {"company": company, "source_channel_ref": ["in", [digits, "+" + digits]],
                               "last_channel": "WhatsApp"},
        ["name", "inbox", "prospect", "status", "assigned_to", "first_reply_at", "ai_mode", "last_inbound_at"],
        as_dict=True, order_by="last_activity_at desc")
    if not conv:
        return False
    inbox = messages._inbox(company, conv.inbox)
    if inbox.channel_type != "WhatsApp":
        return False
    messages.record_outside(company, conv, inbox, update.text or "[message]", keys[0], update.state)
    return True


def on_whatsapp_message(doc, method=None) -> None:
    """``WhatsApp Message.on_update`` hook body. Never raises: a receipt must not break the provider app."""
    import frappe

    try:
        update = update_from_doc(doc)
        if update:
            apply(update)
    except Exception:
        name = getattr(doc, "name", "")
        frappe.log_error(title="WhatsApp receipt could not be applied", message=f"record {name}")
