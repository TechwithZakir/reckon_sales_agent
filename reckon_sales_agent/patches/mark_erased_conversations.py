"""Erased conversations get the explicit ``erased`` mark (the Inbox used to hide them by their title alone).

A conversation titled "Erased contact" is marked erased ONLY with real evidence that the person was erased and nothing is
left to read: the lead is gone, or carries the erased name, or its contact profile has the anonymised time, AND no message
is left. Anything else with that title is a live conversation that was wrongly titled: it is NOT hidden, it keeps its
status, it gets a proper title (the lead's name, else the channel with the date, else "Unnamed contact"), and when it has no
message at all its waiting time is cleared (nothing can be waiting for a reply). A marked row that has messages is unmarked.
Idempotent; deletes nothing."""

from __future__ import annotations

ERASED_TITLE = "Erased contact"
ERASED_NAME = "Erased record"  # a lead erased in full by the data-protection screen


def decide(title: str | None, erased: int | None, message_count: int, *, really_erased: bool) -> str:
    """Pure: ``mark`` (a real erased stub), ``retitle`` (a live conversation wrongly titled), ``unmark`` (marked but has
    messages, so it is live) or ``skip``."""
    if erased:
        return "unmark" if message_count else "skip"
    if (title or "").strip() != ERASED_TITLE:
        return "skip"
    return "mark" if really_erased and not message_count else "retitle"


def evidence(prospect_row: dict | None, anonymised_at) -> bool:
    """Pure: is there real evidence that this person was erased? The lead gone, erased in full, or profile anonymised."""
    if prospect_row is None:
        return True
    return prospect_row.get("business_name") == ERASED_NAME or bool(anonymised_at)


def execute() -> dict:
    import frappe

    from reckon_sales_agent.conversations.service import display_title

    summary = {"marked": 0, "retitled": 0, "unmarked": 0, "waiting_cleared": 0}
    if not frappe.get_meta("Sales Conversation").has_field("erased"):
        return summary
    rows = frappe.get_all("Sales Conversation", filters=[["title", "=", ERASED_TITLE]], fields=[
        "name", "company", "prospect", "erased", "inbox", "creation", "waiting_since", "last_activity_at"], limit=1000000)
    rows += frappe.get_all("Sales Conversation", filters=[["erased", "=", 1], ["title", "!=", ERASED_TITLE]], fields=[
        "name", "company", "prospect", "erased", "inbox", "creation", "waiting_since", "last_activity_at"], limit=1000000)
    for row in rows:
        count = frappe.db.count("Sales Chat Message", {"company": row.company, "conversation": row.name})
        if row.prospect:
            count += frappe.db.count("Sales Chat Message", {"company": row.company, "prospect": row.prospect,
                                                            "conversation": ["is", "not set"]})
        prospect = frappe.db.get_value("Sales Prospect", {"name": row.prospect, "company": row.company}, ["business_name"],
                                       as_dict=True) if row.prospect else None
        profile = frappe.db.get_value("Conv Contact Profile", {"company": row.company, "prospect": row.prospect},
                                      "anonymised_at") if row.prospect else None
        verdict = decide(ERASED_TITLE if not row.erased else "", row.erased, count,
                         really_erased=evidence(prospect, profile))
        if verdict == "mark":
            frappe.db.set_value("Sales Conversation", row.name, {"erased": 1, "status": "Resolved", "waiting_since": None},
                                update_modified=False)
            summary["marked"] += 1
        elif verdict in ("retitle", "unmark"):
            channel = frappe.db.get_value("Conv Inbox", row.inbox, "channel_type") if row.inbox else None
            title = display_title((prospect or {}).get("business_name") if prospect else None, None, channel,
                                  row.last_activity_at or row.creation)
            values = {"title": title[:140]}
            if verdict == "unmark":
                values["erased"] = 0
            if not count and row.waiting_since:
                values["waiting_since"] = None
                summary["waiting_cleared"] += 1
            frappe.db.set_value("Sales Conversation", row.name, values, update_modified=False)
            summary["unmarked" if verdict == "unmark" else "retitled"] += 1
    frappe.db.commit()
    return summary
