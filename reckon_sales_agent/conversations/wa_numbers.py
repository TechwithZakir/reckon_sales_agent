"""A Company with more than one WhatsApp number.

One number is the main one (``Sales Agent Settings.whatsapp_account``): campaigns and new outgoing chats use it. Every other
number the Company connected (a ``Sales WhatsApp Connection`` row each) is an extra number with its own inbox; a reply
goes out from the number the customer wrote to. The Company always comes from the server."""

from __future__ import annotations

MAX_NUMBERS = 5
CONNECTION = "Sales WhatsApp Connection"


def own_accounts(company: str) -> list[str]:
    """The WhatsApp accounts this Company connected itself (Embedded Signup), whatever their state."""
    import frappe

    if not frappe.db.table_exists(CONNECTION):
        return []
    return [a for a in frappe.get_all(CONNECTION, filters={"company": company}, pluck="whatsapp_account") if a]


def main_account(company: str) -> str | None:
    import frappe

    return frappe.db.get_value("Sales Agent Settings", company, "whatsapp_account") or None


def extra_account(company: str, account: str | None) -> str | None:
    """``account`` when it is one of this Company's other numbers, else None (meaning: the main number).

    A disconnected extra number stays an extra number, so its replies are refused and never leave from the main one."""
    if not account or account == main_account(company):
        return None
    return account if account in own_accounts(company) else None


def account_of_inbox(company: str, inbox: str) -> str | None:
    """The extra number an inbox belongs to, or None for the main number."""
    import frappe

    row = frappe.db.get_value("Conv Inbox", inbox, ["company", "channel_type", "whatsapp_account", "external_ref"],
                              as_dict=True)
    if not row or row.get("company") != company or row.get("channel_type") != "WhatsApp":
        return None
    return extra_account(company, row.get("whatsapp_account") or row.get("external_ref"))
