"""Retention purge for conversations (daily cron). Owner: CA1.

Design 16: conversations are kept ``conversation_retention_months`` (default 24, 0 keeps everything). A resolved
conversation past that age is soft-deleted (hidden at once); 14 days later it is removed for good with its messages,
surveys, read states and AI answers, and its Drive files are handed to the Drive module. Audit rows stay and hold no
personal data. Old survey rows and AI answer logs follow their own periods.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from reckon_sales_agent.conversations.i18n import Msg

DEFAULT_MONTHS = 24
GRACE = timedelta(days=14)
AI_LOG_DAYS = 365
CSAT_DAYS = 730
BATCH = 500


# Frappe compares an empty date as year 1 (IFNULL), so "older than X" alone also matches rows with NO date.
# Every "older than" rule below must therefore also say the date is set.
def resolved_before(company: str, line: str) -> list:
    """Resolved conversations, not yet hidden, whose resolved date exists and is older than ``line``."""
    return [["company", "=", company], ["status", "=", "Resolved"], ["deleted_on", "is", "not set"],
            ["resolved_on", "is", "set"], ["resolved_on", "<", line]]


def hidden_before(company: str, line: str) -> list:
    """Conversations that WERE hidden, longer ago than ``line``: the only ones that may be removed for good."""
    return [["company", "=", company], ["deleted_on", "is", "set"], ["deleted_on", "<", line]]


def cutoff(now: datetime, months: int) -> datetime | None:
    """Pure: resolved-before moment for ``months`` of retention (None keeps everything)."""
    return None if not months or months <= 0 else now - timedelta(days=30 * months)


def purge_expired_conversations(now: datetime | None = None) -> int:
    """Cron (daily): returns how many conversations were removed for good."""
    import frappe

    from reckon_sales_agent.conversations import service

    now = service.as_utc(now) if now else service.utcnow()
    if not service._supports_soft_delete():
        return 0
    removed = 0
    for company in frappe.get_all("Sales Agent Settings", pluck="name", limit=5000):
        try:
            removed += _purge_company(company, now)
        except Exception:
            frappe.log_error(title="Conversation retention failed", message=f"company {company}")
    return removed


def preview_expired(company: str | None = None, now: datetime | None = None) -> dict[str, int]:
    """A dry run: how many records the next ``purge_expired_conversations`` would hide and delete. Changes nothing."""
    import frappe

    from reckon_sales_agent.conversations import service

    now = service.as_utc(now) if now else service.utcnow()
    out = {"to_hide": 0, "to_delete": 0, "ai_answers": 0, "surveys": 0}
    if not service._supports_soft_delete():
        return out
    for name in [company] if company else frappe.get_all("Sales Agent Settings", pluck="name", limit=5000):
        months = frappe.db.get_value("Sales Agent Settings", name, "conversation_retention_months")
        line = cutoff(now, DEFAULT_MONTHS if months in (None, "") else int(months))
        if line is not None:
            out["to_hide"] += frappe.db.count("Sales Conversation", resolved_before(name, service.to_site(line)))
        out["to_delete"] += frappe.db.count("Sales Conversation", hidden_before(name, service.to_site(now - GRACE)))
        for key, doctype, days in (("ai_answers", "Conv AI Answer", AI_LOG_DAYS), ("surveys", "Conv CSAT", CSAT_DAYS)):
            if frappe.db.exists("DocType", doctype):
                out[key] += frappe.db.count(doctype, {"company": name,
                                                      "creation": ["<", service.to_site(now - timedelta(days=days))]})
    return out


MAX_MONTHS = 120


def get_months(company: str) -> int:
    import frappe

    months = frappe.db.get_value("Sales Agent Settings", company, "conversation_retention_months")
    return DEFAULT_MONTHS if months in (None, "") else int(months)


def set_months(company: str, actor: str, months) -> int:
    """An administrator chooses how long resolved conversations are kept (0 keeps them for ever)."""
    import frappe

    from reckon_sales_agent.contracts.errors import ValidationFailed
    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "manage_config")
    try:
        value = int(months)
    except (TypeError, ValueError):
        raise ValidationFailed("Enter a number of months, or 0 to keep everything.") from None
    if value < 0 or value > MAX_MONTHS:
        raise ValidationFailed(Msg("Choose between 0 and {0} months.", MAX_MONTHS))
    if not frappe.db.exists("Sales Agent Settings", company):
        raise ValidationFailed("Your company settings are not set up yet.")
    frappe.db.set_value("Sales Agent Settings", company, "conversation_retention_months", value)
    service.audit(company, None, "retention_changed", actor, service.actor_type_of(actor), {"months": value})
    return value


def _purge_company(company: str, now: datetime) -> int:
    import frappe

    from reckon_sales_agent.conversations import service

    line = cutoff(now, get_months(company))
    if line is not None:
        for name in frappe.get_all("Sales Conversation", filters=resolved_before(company, service.to_site(line)),
                                   pluck="name", limit=BATCH):
            frappe.db.set_value("Sales Conversation", name, "deleted_on", service.to_site(now))
            service.audit(company, name, "retention_soft_deleted", None, "System", {})
    gone = 0
    for name in frappe.get_all("Sales Conversation", filters=hidden_before(company, service.to_site(now - GRACE)),
                               pluck="name", limit=BATCH):
        _hard_delete(company, name)
        gone += 1
    for doctype, days in (("Conv AI Answer", AI_LOG_DAYS), ("Conv CSAT", CSAT_DAYS)):
        if frappe.db.exists("DocType", doctype):
            for row in frappe.get_all(doctype, filters={"company": company, "creation": ["<", service.to_site(now - timedelta(days=days))]},
                                      pluck="name", limit=BATCH):
                frappe.delete_doc(doctype, row, force=True, ignore_permissions=True)
    return gone


def _hard_delete(company: str, conversation: str) -> None:
    import frappe

    from reckon_sales_agent.conversations import service

    messages = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": conversation},
                              fields=["name", "attachments_json"], limit=100000)
    files = service._drive_ids(messages)
    for doctype in ("Conv AI Answer", "Conv CSAT", "Conv Read State", "Conv Conversation Label"):
        if frappe.db.exists("DocType", doctype):
            for row in frappe.get_all(doctype, filters={"company": company, "conversation": conversation}, pluck="name",
                                      limit=100000):
                frappe.delete_doc(doctype, row, force=True, ignore_permissions=True)
    for m in messages:
        frappe.delete_doc("Sales Chat Message", m.name, force=True, ignore_permissions=True)
    pending = len(files) - service._erase_drive_files(company, files)
    frappe.delete_doc("Sales Conversation", conversation, force=True, ignore_permissions=True)
    service.audit(company, None, "retention_deleted", None, "System", {"messages": len(messages), "drive_files_pending": pending})
