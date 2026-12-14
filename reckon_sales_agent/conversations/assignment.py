"""Pick an assignee (pure), agent availability and capacity. Owner: CA1.

Round robin and least busy are our own small functions over ``AgentLoad`` rows (public behaviour only; capacity is
clean-room). An agent is a candidate when Online and below capacity. A person with no availability row counts as Offline,
so nobody is given work while away: the conversation stays in Unassigned and the tab count shows it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from reckon_sales_agent.conversations.types import AgentLoad

STALE_AFTER = timedelta(minutes=15)
STRATEGIES = ("Round robin", "Least busy")
_EPOCH = datetime(1970, 1, 1)


def eligible(load: AgentLoad) -> bool:
    if load.status != "Online":
        return False
    return load.capacity is None or load.capacity <= 0 or load.open_count < load.capacity


def _key_time(value: datetime | None) -> datetime:
    return value.replace(tzinfo=None) if value else _EPOCH


def pick_assignee(candidates: list[AgentLoad], strategy: Literal['Round robin', 'Least busy'],
                  last_assigned: str | None) -> str | None:
    """The user to assign, or None when nobody can take it (strategy Off or unknown also gives None)."""
    pool = sorted((c for c in candidates if eligible(c)), key=lambda c: c.user)
    if not pool:
        return None
    if strategy == "Round robin":
        order = [c.user for c in sorted(candidates, key=lambda c: c.user)]  # rotate over everyone, skip the unfit
        fit = {c.user for c in pool}
        start = order.index(last_assigned) + 1 if last_assigned in order else 0
        for step in range(len(order)):
            user = order[(start + step) % len(order)]
            if user in fit:
                return user
        return None
    if strategy == "Least busy":
        return min(pool, key=lambda c: (c.open_count, _key_time(c.last_assigned_at), c.user)).user
    return None


# --------------------------------------------------------------------------- Frappe side


def _members(company: str, inbox: str, team: str | None) -> list[str]:
    import frappe

    users: list[str] = []
    if team:
        row = frappe.db.get_value("Conv Team", {"name": team, "company": company}, ["allow_auto_assign"], as_dict=True)
        if row and row.allow_auto_assign:
            users = frappe.get_all("Conv Team Member", filters={"parent": team, "parenttype": "Conv Team"},
                                   pluck="user", limit=500)
    if not users:
        users = frappe.get_all("Conv Inbox Member", filters={"parent": inbox, "parenttype": "Conv Inbox"},
                               pluck="user", limit=500)
    enabled = set(frappe.get_all("User", filters={"name": ["in", users or [""]], "enabled": 1}, pluck="name"))
    belongs = set(frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1,
                                                                     "user": ["in", users or [""]]}, pluck="user"))
    return sorted(set(users) & enabled & belongs)


def loads(company: str, inbox: str, users: list[str], default_capacity: int | None) -> tuple[list[AgentLoad], str | None]:
    """AgentLoad rows for ``users`` and the user who was given the inbox's last auto assignment."""
    import json

    import frappe

    from reckon_sales_agent.conversations import service

    status = {r.user: r for r in frappe.get_all("Conv Agent Status", filters={"company": company, "user": ["in", users or [""]]},
                                                 fields=["user", "status", "capacity_override"], limit=500)}
    counts: dict[str, int] = {}
    for user in frappe.get_all("Sales Conversation", filters={"company": company, "status": "Open",
                                                              "assigned_to": ["in", users or [""]]},
                               pluck="assigned_to", limit=100000):
        counts[user] = counts.get(user, 0) + 1
    last_at: dict[str, datetime] = {}
    last_user = None
    events = frappe.get_all("Conv Audit Event", filters={"company": company, "event": "assigned_auto"},
                            fields=["detail_json", "creation"], order_by="creation desc", limit=300)
    for event in events:
        try:
            detail = json.loads(event.detail_json or "{}")
        except ValueError:
            continue
        if detail.get("inbox") != inbox:
            continue
        who = detail.get("user")
        if last_user is None:
            last_user = who
        last_at.setdefault(who, service.as_utc(event.creation))
    out = []
    for user in users:
        row = status.get(user)
        capacity = (row.capacity_override if row and row.capacity_override else None) or default_capacity or None
        out.append(AgentLoad(user=user, open_count=counts.get(user, 0), status=(row.status if row else "Offline"),
                             capacity=capacity, last_assigned_at=last_at.get(user)))
    return out, last_user


def auto_assign(company: str, conversation: str) -> str | None:
    """Assign by the inbox's strategy (sticky contact first). Returns the user, or None when nobody fits or it is Off."""
    import frappe

    from reckon_sales_agent.conversations import service

    conv = frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company},
                               ["inbox", "team", "assigned_to", "prospect", "status"], as_dict=True)
    if not conv or conv.assigned_to or not conv.inbox:
        return None
    inbox = frappe.db.get_value("Conv Inbox", {"name": conv.inbox, "company": company},
                                ["auto_assignment", "max_open_per_agent", "default_team"], as_dict=True)
    if not inbox or inbox.auto_assignment not in STRATEGIES:
        return None
    team = conv.team or inbox.default_team
    users = _members(company, conv.inbox, team)
    rows, last_user = loads(company, conv.inbox, users, inbox.max_open_per_agent)
    by_user = {r.user: r for r in rows}
    chosen = None
    if conv.prospect:  # stickiness: the person who last owned a conversation with this contact, if free
        previous = frappe.get_all("Sales Conversation", filters={"company": company, "prospect": conv.prospect,
                                                                 "assigned_to": ["is", "set"],
                                                                 "name": ["!=", conversation]},
                                  pluck="assigned_to", order_by="modified desc", limit=1)
        if previous and previous[0] in by_user and eligible(by_user[previous[0]]):
            chosen = previous[0]
    chosen = chosen or pick_assignee(rows, inbox.auto_assignment, last_user)
    if not chosen:
        return None
    service.assign_internal(company, conversation, "system", chosen, team if not conv.team else None, auto=True)
    return chosen


def set_my_status(company: str, user: str, status: Literal['Online', 'Busy', 'Offline']) -> None:
    import frappe

    from reckon_sales_agent.conversations import service

    if status not in ("Online", "Busy", "Offline"):
        raise service.ValidationFailed("Choose Online, Busy or Offline.")
    name = frappe.db.get_value("Conv Agent Status", {"company": company, "user": user})
    now = service.to_site(service.utcnow())
    if name:
        frappe.db.set_value("Conv Agent Status", name, {"status": status, "last_seen": now})
        return
    # Uniqueness of (company, user) is kept here, not by a database index: a second concurrent insert is removed.
    doc = frappe.get_doc({"doctype": "Conv Agent Status", "company": company, "user": user, "status": status,
                          "auto_offline": 1, "last_seen": now}).insert(ignore_permissions=True)
    rows = frappe.get_all("Conv Agent Status", filters={"company": company, "user": user}, pluck="name",
                          order_by="creation asc, name asc", limit=5)
    if len(rows) > 1 and rows[0] != doc.name:
        frappe.delete_doc("Conv Agent Status", doc.name, force=True, ignore_permissions=True)
        frappe.db.set_value("Conv Agent Status", rows[0], {"status": status, "last_seen": now})


def touch_presence(company: str, user: str) -> None:
    """Called by the list endpoints: someone looking at the desk is still there."""
    import frappe

    from reckon_sales_agent.conversations import service

    name = frappe.db.get_value("Conv Agent Status", {"company": company, "user": user})
    if name:
        frappe.db.set_value("Conv Agent Status", name, "last_seen", service.to_site(service.utcnow()),
                            update_modified=False)


def mark_stale_offline(now: datetime | None = None) -> int:
    """Cron (every 5 minutes): agents who opted into auto-offline and were not seen for 15 minutes go Offline."""
    import frappe

    from reckon_sales_agent.conversations import service

    now = now or service.utcnow()
    cutoff = service.to_site(now - STALE_AFTER)
    rows = frappe.get_all("Conv Agent Status", filters={"status": ["!=", "Offline"], "auto_offline": 1,
                                                        "last_seen": ["<", cutoff]}, pluck="name", limit=2000)
    for name in rows:
        frappe.db.set_value("Conv Agent Status", name, "status", "Offline")
    return len(rows)
