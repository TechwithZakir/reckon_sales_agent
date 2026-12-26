"""What was said earlier, for the reply writer: every channel, one Company, one person. Owner: CA4.

The current conversation is always read. Earlier conversations of the same person are added only when the channel proves who
they are (``data_guard.is_verified``), so what an anonymous website visitor types can never pull up someone else's chats.
Private notes, deleted conversations and replies that were never sent (drafts, cancelled, failed) are left out: the writer
must not assume the customer read them. ``clip`` and ``journey_values`` are pure.
"""

from __future__ import annotations

HISTORY_ROWS = 16
TURN_CHARS = 600
TOTAL_CHARS = 3400          # the runner cuts a data block at 3800 from the end, which would lose the newest turns
UNSENT = ("Pending approval", "Draft", "Cancelled", "Failed")
EARLIER_CONVERSATIONS = 5
FIELDS = ["message_type", "sender_type", "body_text", "text", "delivery_status", "creation"]


def who(row: dict) -> str:
    if row["message_type"] == "Incoming":
        return "Customer"
    return "Assistant" if row.get("sender_type") == "Assistant" else "Agent"


def turns(rows: list[dict]) -> list[tuple[str, str]]:
    """``(who, text)`` pairs from rows that are oldest first."""
    return [(who(r), (r.get("body_text") or r.get("text") or "")[:TURN_CHARS]) for r in rows]


def sent(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["message_type"] == "Incoming" or r.get("delivery_status") not in UNSENT]


def clip(lines: list[str], limit: int = TOTAL_CHARS) -> list[str]:
    """The newest lines that fit in ``limit`` characters, oldest first. The newest line is always kept (cut if need be)."""
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        if used + len(line) + 1 > limit:
            if not kept:
                kept.append(line[:limit])
            break
        kept.append(line)
        used += len(line) + 1
    return kept[::-1]


def journey_values(journey) -> dict[str, str]:
    """The two data blocks the answer prompts take from ``journey.Journey``."""
    stage = getattr(journey, "stage", "new")
    summary = " ".join(str(getattr(journey, "summary", "") or "").split())[:900]
    step = " ".join(str(getattr(journey, "next_step", "") or "").split())[:300]
    return {"contact_history": f"Stage: {stage}. {summary}".strip() if summary or stage != "new" else "(nothing known)",
            "next_step": step or "(none)"}


def _rows(company: str, filters: dict) -> list[dict]:
    """Newest first."""
    import frappe

    return frappe.get_all("Sales Chat Message", filters={"company": company, "private": 0,
                                                         "message_type": ["in", ["Incoming", "Outgoing"]], **filters},
                          fields=FIELDS, order_by="creation desc", limit=HISTORY_ROWS)


def current(company: str, conversation: str) -> list[dict]:
    """This conversation's newest messages, oldest first, unsent replies included."""
    return _rows(company, {"conversation": conversation})[::-1]


def earlier(company: str, conversation: str, prospect: str, before) -> list[dict]:
    """The same person's messages in their other conversations from before ``before``, oldest first."""
    import frappe

    others = frappe.get_all("Sales Conversation", filters={"company": company, "prospect": prospect,
                                                           "name": ["!=", conversation], "deleted_on": ["is", "not set"]},
                            pluck="name", order_by="last_activity_at desc", limit=EARLIER_CONVERSATIONS)
    if not others:
        return []
    return _rows(company, {"conversation": ["in", others], "prospect": prospect, "creation": ["<", before]})[::-1]


def for_writer(company: str, conversation: str, prospect: str | None, verified: bool,
               rows: list[dict] | None = None) -> list[tuple[str, str]]:
    """What the writer is given: sent messages only, newest ``HISTORY_ROWS``, across conversations when ``verified``."""
    rows = current(company, conversation) if rows is None else rows
    kept = sent(rows)
    if verified and prospect and rows and len(kept) < HISTORY_ROWS:
        kept = sent(earlier(company, conversation, prospect, rows[0]["creation"])) + kept
    return turns(kept[-HISTORY_ROWS:])
