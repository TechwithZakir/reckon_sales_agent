"""Which Company does a WhatsApp webhook message belong to? (ES2). Owner: CA1.

One shared Meta app and one callback URL receive the messages of many Companies, each with their own WhatsApp number (a
``WhatsApp Account`` with its ``phone_id`` and ``business_id``). The Company is always worked out on the server from the
ids in the payload (``entry[].id`` is the WABA id, ``changes[].value.metadata.phone_number_id`` the number) matched with
our own records, never from anything the sender wrote. An account that no Company uses, or that two Companies use, files
nothing: a customer's chat must never reach another Company's inbox.

A dropped message is logged as an event name and the last four characters of the id with a short hash; never the body,
a name, a number, a token or a secret.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

MAX_TARGETS = 200
ID = re.compile(r"^[0-9A-Za-z_.:-]{1,64}$")


@dataclass(frozen=True)
class Target:
    waba_id: str | None
    phone_id: str | None


def _id(value) -> str | None:
    text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    return text if ID.match(text) else None


def extract_targets(payload) -> list[Target]:
    """Pure: every (WABA id, phone number id) pair a webhook POST names. Several entries and changes are fine; anything
    that is not shaped like Meta's message payload is ignored."""
    out: list[Target] = []
    entries = payload.get("entry") if isinstance(payload, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        waba = _id(entry.get("id"))
        changes = entry.get("changes")
        for change in changes if isinstance(changes, list) else []:
            if not isinstance(change, dict) or change.get("field") not in (None, "messages"):
                continue
            value = change.get("value")
            meta = value.get("metadata") if isinstance(value, dict) else None
            phone = _id(meta.get("phone_number_id")) if isinstance(meta, dict) else None
            target = Target(waba, phone)
            if (waba or phone) and target not in out:
                out.append(target)
            if len(out) >= MAX_TARGETS:
                return out
    return out


def label(value) -> str:
    """What a log may say about an id: its last four characters and a short hash."""
    text = str(value or "")
    return f"…{text[-4:]} #{hashlib.sha256(text.encode()).hexdigest()[:8]}"


def _drop(event: str, value) -> None:
    import frappe

    name = f"{event} {label(value)}"
    frappe.log_error(title="WhatsApp message dropped", message=name)


def account_for(waba_id: str | None, phone_id: str | None) -> str | None:
    """The one ``WhatsApp Account`` these ids name, or None (unknown, ambiguous, or the two ids disagree)."""
    import frappe

    if phone_id:
        rows = frappe.get_all("WhatsApp Account", filters={"phone_id": phone_id}, fields=["name", "business_id"], limit=3)
        if len(rows) != 1:
            return None
        if waba_id and rows[0].business_id and rows[0].business_id != waba_id:
            return None
        return rows[0].name
    if waba_id:
        rows = frappe.get_all("WhatsApp Account", filters={"business_id": waba_id}, pluck="name", limit=3)
        return rows[0] if len(rows) == 1 else None
    return None


def company_for_account(account: str | None) -> str | None:
    """The Company that uses this account: exactly one, else None."""
    import frappe

    from reckon_sales_agent.conversations.channels.whatsapp import resolve_company

    if not account:
        return None
    companies = frappe.get_all("Sales Agent Settings", filters={"whatsapp_account": account}, pluck="name", limit=5)
    if frappe.db.table_exists("Sales WhatsApp Connection"):  # a Company's other numbers
        companies += frappe.get_all("Sales WhatsApp Connection", pluck="company", limit=5,
                                    filters={"whatsapp_account": account, "status": ["!=", "Disconnected"]})
    return resolve_company(account, companies)


def company_for_target(target: Target) -> str | None:
    return company_for_account(account_for(target.waba_id, target.phone_id))


def route_payload(payload) -> tuple[list[tuple[Target, str]], int]:
    """(each target with its Company, how many were dropped). Drops are logged without the body."""
    routed, dropped = [], 0
    for target in extract_targets(payload):
        company = company_for_target(target)
        if company:
            routed.append((target, company))
        else:
            dropped += 1
            _drop("unknown_account", target.phone_id or target.waba_id)
    return routed, dropped


def apply_statuses(payload) -> int:
    """Delivery receipts in a webhook POST, filed onto the Company that owns the number they name. Returns how many changed
    a message. An unknown number is dropped (logged without the body)."""
    import dataclasses

    from reckon_sales_agent.conversations import wa_status

    changed = 0
    for waba, phone, update in wa_status.updates_from_payload(payload):
        account = account_for(waba, phone)
        if not account or not company_for_account(account):
            _drop("unknown_account", phone or waba)
            continue
        changed += 1 if wa_status.apply(dataclasses.replace(update, account=account)) else 0
    return changed


def note_webhook_targets() -> None:
    """``before_request`` hook (wire it with the signature check): remember which ids this POST names, so the record the
    provider app saves can be cross-checked. Never raises, never logs the body."""
    import frappe

    try:
        from reckon_sales_agent.conversations.channels.whatsapp import WEBHOOK_PATH

        request = getattr(frappe.local, "request", None)
        if request is None or request.method != "POST" or request.path.rstrip("/") != WEBHOOK_PATH:
            return
        data = json.loads((request.get_data() or b"{}").decode("utf-8"))
        frappe.local.rsa_wa_targets = extract_targets(data)
        from reckon_sales_agent.conversations import wa_connection

        wa_connection.on_template_event(data)  # a template's new status: that Company reads its templates again
        apply_statuses(data)  # receipts for messages we sent with a Company's own number
    except Exception:
        frappe.local.rsa_wa_targets = []


def company_for_doc(doc) -> str | None:
    """The Company of an inbound ``WhatsApp Message`` record, or None to drop it.

    The record's own account decides. When the webhook request that created it is known, the account must be one the
    payload names (a mismatch is dropped). With no account on the record, the payload's ids decide, but only when they
    all point to one Company."""
    import frappe

    account = doc.get("whatsapp_account")
    company = company_for_account(account)
    targets = getattr(frappe.local, "rsa_wa_targets", None) or []
    if not targets:
        if not company:
            _drop("unknown_account", account)
        return company
    named = {company_for_target(t) for t in targets}
    if company:
        if company not in named:
            _drop("account_mismatch", account)
            return None
        return company
    named.discard(None)
    if len(named) == 1:
        return next(iter(named))
    _drop("unknown_account", account or targets[0].phone_id or targets[0].waba_id)
    return None
