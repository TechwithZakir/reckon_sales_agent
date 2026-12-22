"""Erased conversations get the explicit ``erased`` mark (the Inbox used to hide them by their title alone).

Only a real stub is marked: titled "Erased contact" AND with no messages left. Such a stub is also resolved and its waiting
time cleared, so nothing counts it as work. A conversation that merely carries that title but still has messages is a live
lead (some script named it): it is NOT marked; it gets its lead's business name as title so the Inbox shows it.
Idempotent; deletes nothing."""

from __future__ import annotations

ERASED_TITLE = "Erased contact"


def decide(title: str | None, erased: int | None, message_count: int) -> str:
    """Pure: ``mark`` (a real erased stub), ``retitle`` (a live lead wrongly titled) or ``skip``."""
    if erased or (title or "").strip() != ERASED_TITLE:
        return "skip"
    return "retitle" if message_count else "mark"


def execute() -> dict:
    import frappe

    summary = {"marked": 0, "retitled": 0}
    if not frappe.get_meta("Sales Conversation").has_field("erased"):
        return summary
    rows = frappe.get_all("Sales Conversation", filters={"title": ERASED_TITLE}, fields=["name", "company", "prospect", "erased"],
                          limit=1000000)
    for row in rows:
        count = frappe.db.count("Sales Chat Message", {"company": row.company, "prospect": row.prospect}) if row.prospect else 0
        count += frappe.db.count("Sales Chat Message", {"company": row.company, "conversation": row.name})
        verdict = decide(ERASED_TITLE, row.erased, count)
        if verdict == "mark":
            frappe.db.set_value("Sales Conversation", row.name, {"erased": 1, "status": "Resolved", "waiting_since": None},
                                update_modified=False)
            summary["marked"] += 1
        elif verdict == "retitle":
            name = frappe.db.get_value("Sales Prospect", {"name": row.prospect, "company": row.company}, "business_name")
            frappe.db.set_value("Sales Conversation", row.name, "title", (name or "Unnamed contact")[:140], update_modified=False)
            summary["retitled"] += 1
    frappe.db.commit()
    return summary
