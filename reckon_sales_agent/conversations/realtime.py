"""Realtime hints (ids only) to permitted users, and the polling fallback. Owner: CA1.

An event carries ``{type, conversation, inbox, at}`` and nothing else: no text, names or contact data. It goes to each
person who may see that conversation (the same ``can_view`` rule as every list), so a restricted agent never learns a
conversation exists. ``changes_since`` answers the same question from the database for clients that missed events. A failed
publish never fails the change (realtime is a hint, polling is the truth).
"""

from __future__ import annotations

from reckon_sales_agent.conversations.types import ConversationFacts, ConvEvent, UserCtx

MAX_RECIPIENTS = 300


def payload(event: ConvEvent) -> dict:
    return {"type": event.type, "conversation": event.conversation, "inbox": event.inbox,
            "at": event.at.isoformat().replace("+00:00", "Z")}


def recipients(ctxs: list[UserCtx], facts: ConversationFacts) -> list[str]:
    """Pure: the users among ``ctxs`` who may see a conversation with ``facts`` (sorted, no duplicates)."""
    from reckon_sales_agent.conversations import permissions

    return sorted({c.user for c in ctxs if permissions.can_view(c, facts)})


def _company_ctxs(company: str) -> list[UserCtx]:
    import frappe

    from reckon_sales_agent.conversations import permissions

    out = []
    users = frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1}, pluck="user",
                           limit=MAX_RECIPIENTS)
    for user in sorted(set(users)):
        try:
            out.append(permissions.user_ctx(user))
        except Exception:  # someone with no desk role is simply not a recipient
            continue
    return out


def publish(company: str, event: ConvEvent) -> None:
    import frappe

    from reckon_sales_agent.constants import CONV_REALTIME_EVENT
    from reckon_sales_agent.conversations import permissions

    try:
        facts = permissions.facts_for(company, event.conversation)
        if facts is None:
            return
        for user in recipients(_company_ctxs(company), facts):
            frappe.publish_realtime(CONV_REALTIME_EVENT, payload(event), user=user, after_commit=True)
    except Exception:
        frappe.log_error(title="Conversation live update failed", message=f"conversation {event.conversation}")


def changes_since(company: str, ctx: UserCtx, since: str, limit: int = 200) -> tuple[list[ConvEvent], str]:
    """Conversations ``ctx`` may see that changed after the cursor ``since`` ("" = the last hour), and the next cursor."""
    from datetime import timedelta

    import frappe

    from reckon_sales_agent.conversations import permissions, service

    if ctx.company != company:
        raise service.PermissionDenied(permissions.DENIED)
    limit = max(1, min(int(limit or 200), 500))
    stamp, _, name = (since or "").partition("|")
    start = service.as_utc(stamp) if stamp else service.utcnow() - timedelta(hours=1)
    found = []
    for group in permissions.groups_for(ctx):
        if stamp:  # strictly newer rows, then the rows of the same moment whose name sorts after the cursor's
            queries = [group + [["modified", ">", service.to_site(start)]],
                       group + [["modified", "=", service.to_site(start)], ["name", ">", name]]]
        else:
            queries = [group + [["modified", ">=", service.to_site(start)]]]
        for query in queries:
            found += frappe.get_all("Sales Conversation", filters=query, fields=["name", "inbox", "modified", "creation"],
                                    order_by="modified asc, name asc", limit=limit + 1)
    found.sort(key=lambda r: (service.as_utc(r.modified), r.name))
    if stamp:
        found = [r for r in found if (service.as_utc(r.modified), r.name) > (start, name)]
    page = found[:limit]
    events = [ConvEvent("conversation_created" if r.modified == r.creation else "conversation_updated", r.name,
                        r.inbox or "", service.as_utc(r.modified)) for r in page]
    cursor = f"{service.iso(page[-1].modified)}|{page[-1].name}" if page else (since or "")
    return events, cursor
