"""Open, find and change conversations: status, priority, assignment, labels, read state, privacy. Owner: CA1.

Rules every function here follows:

* ``company`` is the first argument, comes from the server, and is re-checked against each record touched
  (``own``). A record of another Company looks exactly like a missing one.
* ``actor`` is a user, or ``system`` / ``rule:<title>`` / ``assistant``. A real user is checked with
  ``permissions.assert_can`` before anything changes, so the API layer cannot forget to.
* Every change writes a Conv Audit Event (ids and field names only, never message text) and, where a person would
  expect it in the thread, an Activity line. Realtime and rules run after the change and never undo it.
* Datetimes are kept in the site's time zone without a zone (the rest of the app does the same); the pure modules work
  in UTC. ``to_site`` and ``as_utc`` convert at the edge.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.types import (
    ChannelType,
    ConversationFilters,
    ConversationRow,
    ConvEvent,
    Priority,
    Status,
    UserCtx,
)

UTC = timezone.utc
STATUSES = ("Open", "Pending", "Snoozed", "Resolved")
PRIORITIES = ("None", "Low", "Medium", "High", "Urgent")
CHANNELS = ("Website", "Email", "WhatsApp", "Messenger", "Instagram", "Telegram", "API")
SLA_STATES = ("None", "Ok", "At risk", "Breached")
ACTIVE_STATUSES = ("Open", "Pending")  # what the lists and counts show unless a status filter says otherwise
SYSTEM_ACTORS = ("system", "assistant", "Administrator")
# Sales Chat Message.channel (an old Select) names the channels differently; Telegram and API have no option there yet
# (lead request in ca1-notes.md), so they are stored as "Web Chat" and the inbox keeps the true channel.
MESSAGE_CHANNEL = {"Website": "Web Chat", "Email": "Email", "WhatsApp": "WhatsApp", "Messenger": "Messenger",
                   "Instagram": "Instagram", "Telegram": "Web Chat", "API": "Web Chat"}
MAX_LIMIT = 100
MAX_SNOOZE = timedelta(days=90)
_USER = re.compile(r"^[^@\s]+@[^@\s]+$|^Administrator$")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_NAME = re.compile(r"^[\w\-. :@]{1,140}$")
LIST_FIELDS = ["name", "display_id", "inbox", "prospect", "title", "status", "priority", "assigned_to", "team",
               "labels_text", "last_activity_at", "last_message_preview", "unread_for_agent", "last_inbound_at",
               "sla_state", "waiting_since", "ai_mode", "last_channel", "creation"]


# --------------------------------------------------------------------------- time


def site_tz() -> ZoneInfo | timezone:
    try:
        import frappe

        return ZoneInfo(frappe.utils.get_system_timezone())
    except Exception:  # outside a site (tests): UTC
        return UTC


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_site(value: datetime | None) -> datetime | None:
    """A datetime as a Frappe value: site-time, no zone. A naive value is taken to be site time already."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(site_tz()).replace(tzinfo=None)


def as_utc(value) -> datetime | None:
    """A stored value (site-time naive, or an ISO string) as an aware UTC datetime."""
    if value in (None, ""):
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00").replace(" ", "T"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=site_tz())
    return value.astimezone(UTC)


def iso(value) -> str | None:
    moment = as_utc(value)
    return moment.isoformat().replace("+00:00", "Z") if moment else None


# --------------------------------------------------------------------------- shared helpers


def audit(company: str, conversation: str | None, event: str, actor: str | None, actor_type: str = "User",
          detail: dict | None = None) -> None:
    """One Conv Audit Event. ``detail`` holds ids and short values only: never message text, tokens or addresses."""
    import frappe

    frappe.get_doc({"doctype": "Conv Audit Event", "company": company, "conversation": conversation, "event": event,
                    "actor": actor, "actor_type": actor_type if actor_type in ("User", "Assistant", "Rule", "System", "Visitor")
                    else "User", "detail_json": json.dumps(detail or {}, sort_keys=True)[:4000]}).insert(
        ignore_permissions=True)


def actor_type_of(actor: str | None) -> str:
    if not actor or actor == "system":
        return "System"
    if actor.startswith("rule:"):
        return "Rule"
    if actor.startswith("assistant"):
        return "Assistant"
    return "User"


def _is_person(actor: str | None) -> bool:
    if actor == "Administrator":
        return _admin_at_the_screen()
    return bool(actor) and actor not in SYSTEM_ACTORS and not actor.startswith(("rule:", "assistant"))


def _admin_at_the_screen() -> bool:
    """Administrator counts as a person only when given access to a Company and signed in through the browser.

    Background jobs have no web request, and ``set_user`` or an API key leaves the session id equal to the user name, so
    none of those can approve anything.
    """
    try:
        import frappe
    except ImportError:
        return False
    session = getattr(frappe, "session", None)
    if not getattr(getattr(frappe, "local", None), "request", None) or getattr(session, "user", None) != "Administrator":
        return False
    if getattr(session, "sid", None) in (None, "", "Administrator"):
        return False
    return bool(frappe.db.exists("Tenant User Assignment", {"user": "Administrator", "active": 1}))


def own(company: str, doctype: str, name: str, fields: list[str] | str | None = None):
    """A record of ``company`` (as a row dict or a field value); raises the same error for missing and foreign."""
    import frappe

    if not name or not company:
        raise PermissionDenied("You do not have permission to do this.")
    value = frappe.db.get_value(doctype, {"name": name, "company": company}, fields or "name",
                                as_dict=isinstance(fields, list))
    if not value:
        raise PermissionDenied("You do not have permission to do this.")
    return value


def authorize(company: str, actor: str | None, action: str, conversation: str | None = None) -> UserCtx | None:
    """Check ``actor`` may ``action`` (a person only; system, rules and the assistant are checked by their own policy)."""
    if not _is_person(actor):
        return None
    from reckon_sales_agent.conversations import permissions

    ctx = permissions.user_ctx(actor)
    if ctx.company != company:
        raise PermissionDenied(permissions.DENIED)
    permissions.assert_can(ctx, action, conversation)
    return ctx


def _company_lock(company: str) -> None:
    """Serialise the writers of one Company (display ids, find-or-create) on the Company's settings row."""
    import frappe

    if not frappe.db.get_value("Sales Agent Settings", company, "name", for_update=True):
        from reckon_sales_agent.usage import get_settings

        get_settings(company)
        frappe.db.get_value("Sales Agent Settings", company, "name", for_update=True)


def _full_name(user: str | None) -> str:
    import frappe

    if not user:
        return ""
    return str(frappe.db.get_value("User", user, "full_name") or user)


def _publish(company: str, conversation: str, inbox: str | None, kind: str = "conversation_updated") -> None:
    from reckon_sales_agent.conversations import realtime

    realtime.publish(company, ConvEvent(kind, conversation, inbox or "", utcnow()))


def _after_change(company: str, conversation: str, inbox: str | None, event: str = "Conversation updated") -> None:
    """Realtime then rules; a failure here never undoes the change."""
    import frappe

    from reckon_sales_agent.conversations import rules

    _publish(company, conversation, inbox)
    try:
        rules.run(company, event, conversation, depth=rules.current_depth())
    except Exception:
        frappe.log_error(title="Conversation rules failed", message=f"conversation {conversation}")


def _activity(company: str, conversation: str, text: str, actor: str | None) -> None:
    from reckon_sales_agent.conversations import messages

    messages.add_activity(company, conversation, text, actor)


def _supports_soft_delete() -> bool:
    import frappe

    try:
        return bool(frappe.get_meta("Sales Conversation").has_field("deleted_on"))
    except Exception:
        return False


# --------------------------------------------------------------------------- reads


def get(company: str, conversation: str) -> Any:
    """The conversation document, only when it belongs to ``company``."""
    import frappe

    own(company, "Sales Conversation", conversation)
    return frappe.get_doc("Sales Conversation", conversation)


def validate_filters(raw: dict) -> ConversationFilters:
    """The filter schema of design 5.2. Unknown fields, bad values or too many entries are refused, never ignored."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ValidationFailed("The filter is not valid.")
    allowed = {"status", "assignee", "team", "inbox", "channel", "label", "priority", "sla_state", "waiting",
               "created_between", "last_activity_between", "text", "attribute"}
    unknown = set(raw) - allowed
    if unknown:
        raise ValidationFailed("One of the filters is not available.")

    def many(key: str, choices: tuple | None = None, pattern=_NAME) -> tuple:
        value = raw.get(key)
        if value in (None, "", []):
            return ()
        value = [value] if isinstance(value, str) else value
        if not isinstance(value, (list, tuple)) or len(value) > 20:
            raise ValidationFailed("A filter has too many choices.")
        out = tuple(str(v) for v in value)
        for item in out:
            if (choices is not None and item not in choices) or (choices is None and not pattern.match(item)):
                raise ValidationFailed("Choose a value from the list.")
        return out

    def one(key: str) -> str | None:
        value = raw.get(key)
        if value in (None, ""):
            return None
        if not isinstance(value, str) or not _NAME.match(value):
            raise ValidationFailed("Choose a value from the list.")
        return value

    def between(key: str):
        value = raw.get(key)
        if value in (None, "", []):
            return None
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValidationFailed("Give a start and an end date.")
        try:
            start, end = (as_utc(v) for v in value)
        except (ValueError, TypeError):
            raise ValidationFailed("That date does not look right.") from None
        if end < start or end - start > timedelta(days=366):
            raise ValidationFailed("Choose a range of up to one year.")
        return (start, end)

    assignee = one("assignee")
    if assignee and assignee not in ("me", "unassigned") and not _USER.match(assignee):
        raise ValidationFailed("Choose a person from the list.")
    text = raw.get("text")
    if text not in (None, "") and (not isinstance(text, str) or len(text) > 100):
        raise ValidationFailed("Search for up to 100 characters.")
    waiting = raw.get("waiting")
    if waiting not in (None, True, False):
        raise ValidationFailed("The filter is not valid.")
    attribute = raw.get("attribute") or {}
    if not isinstance(attribute, dict) or len(attribute) > 5 or any(
            not _KEY.match(str(k)) or not isinstance(v, (str, int, float, bool)) or len(str(v)) > 100
            for k, v in attribute.items()):
        raise ValidationFailed("An attribute filter is not valid.")
    return ConversationFilters(
        status=many("status", STATUSES), assignee=assignee, team=one("team"), inbox=many("inbox"),
        channel=many("channel", CHANNELS), label=many("label"), priority=many("priority", PRIORITIES),
        sla_state=many("sla_state", SLA_STATES), waiting=waiting, created_between=between("created_between"),
        last_activity_between=between("last_activity_between"), text=(text or "").strip() or None,
        attribute={str(k): str(v) for k, v in attribute.items()})


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


ERASED_TITLE = "Erased contact"  # the title an erased person's conversation keeps; it is NOT what hides it (see ``erased``)


def not_erased_clause() -> list[list]:
    """The one filter that hides erased conversations, used by the Inbox list, its counts and Home alike.

    Only the explicit ``erased`` mark hides a row: a real conversation with a blank or odd title is still listed."""
    import frappe

    try:
        if not frappe.get_meta("Sales Conversation").has_field("erased"):
            return []
    except Exception:  # noqa: BLE001
        return []
    return [["erased", "!=", 1]]


def display_title(business_name: str | None, title: str | None, channel: str | None = None,
                  at: datetime | None = None) -> str:
    """Pure: what the list shows for a conversation: the lead's business name, else the stored title, else the channel
    with the time, else a plain fallback. Never blank."""
    for text in (business_name, title):
        if text and text.strip() and text.strip() != ERASED_TITLE:
            return text.strip()[:140]
    if channel and at:
        return f"{channel} {at.strftime('%d %b %H:%M')}"
    return channel or "Unnamed contact"


def _filter_clauses(company: str, ctx: UserCtx, filters: ConversationFilters, tab: str) -> list[list] | None:
    """AND filters for the chosen tab and filter set; None when the filters can match nothing."""
    import frappe

    clauses: list[list] = [["status", "in", list(filters.status or ACTIVE_STATUSES)], *not_erased_clause()]
    if _supports_soft_delete():
        clauses.append(["deleted_on", "is", "not set"])
    if tab == "mine":
        clauses.append(["assigned_to", "=", ctx.user])
    elif tab == "unassigned":
        clauses.append(["assigned_to", "is", "not set"])
    elif tab != "all":
        raise ValidationFailed("Choose Mine, Unassigned or All.")
    if filters.assignee == "me":
        clauses.append(["assigned_to", "=", ctx.user])
    elif filters.assignee == "unassigned":
        clauses.append(["assigned_to", "is", "not set"])
    elif filters.assignee:
        clauses.append(["assigned_to", "=", filters.assignee])
    if filters.team:
        clauses.append(["team", "=", filters.team])
    inboxes = list(filters.inbox)
    if filters.channel:
        by_channel = frappe.get_all("Conv Inbox", filters={"company": company, "channel_type": ["in", list(filters.channel)]},
                                    pluck="name", limit=500)
        inboxes = [i for i in inboxes if i in by_channel] if inboxes else by_channel
        if not inboxes:
            return None
    if inboxes:
        clauses.append(["inbox", "in", inboxes])
    if filters.priority:
        clauses.append(["priority", "in", list(filters.priority)])
    if filters.sla_state:
        clauses.append(["sla_state", "in", list(filters.sla_state)])
    if filters.waiting is True:
        clauses.append(["waiting_since", "is", "set"])
    elif filters.waiting is False:
        clauses.append(["waiting_since", "is", "not set"])
    if filters.created_between:
        clauses.append(["creation", "between", [to_site(filters.created_between[0]), to_site(filters.created_between[1])]])
    if filters.last_activity_between:
        clauses.append(["last_activity_at", "between", [to_site(filters.last_activity_between[0]),
                                                        to_site(filters.last_activity_between[1])]])
    if filters.label:
        label_names = frappe.get_all("Conv Label", filters={"company": company, "name": ["in", list(filters.label)]},
                                     pluck="name", limit=50)
        names = set(frappe.get_all("Conv Conversation Label", filters={"company": company, "label": ["in", label_names or [""]]},
                                   pluck="conversation", limit=50000))
        if not names:
            return None
        clauses.append(["name", "in", sorted(names)])
    if filters.text:
        clauses.append(["last_message_preview", "like", _like(filters.text)])
    if filters.attribute:
        prospects = None
        for key, value in filters.attribute.items():
            found = set(frappe.get_all("Conv Contact Profile", filters={
                "company": company, "attributes_json": ["like", _like(f'"{key}": {json.dumps(value)}')]},
                pluck="prospect", limit=50000))
            prospects = found if prospects is None else prospects & found
        if not prospects:
            return None
        clauses.append(["prospect", "in", sorted(prospects)])
    return clauses


def _encode_cursor(row) -> str:
    return f"{iso(row.last_activity_at) or ''}|{row.name}"


def _decode_cursor(cursor: str | None):
    if not cursor:
        return None
    stamp, _, name = cursor.partition("|")
    try:
        return as_utc(stamp), name
    except (ValueError, TypeError):
        raise ValidationFailed("The page marker is not valid.") from None


def list_rows(company: str, ctx: UserCtx, filters: ConversationFilters, tab: Literal['mine', 'unassigned', 'all'],
              cursor: str | None, limit: int = 30) -> tuple[list[ConversationRow], str | None, dict[str, int]]:
    """One page of the conversations ``ctx`` may see, newest activity first, with tab counts and the next cursor."""
    import frappe

    from reckon_sales_agent.conversations import permissions

    if ctx.company != company:
        raise PermissionDenied(permissions.DENIED)
    permissions.assert_can(ctx, "view")
    limit = max(1, min(int(limit or 30), MAX_LIMIT))
    clauses = _filter_clauses(company, ctx, filters, tab)
    counts_ = counts(company, ctx)
    if clauses is None:
        return [], None, counts_
    after = _decode_cursor(cursor)
    found = []
    for group in permissions.groups_for(ctx):  # disjoint groups: plain queries, merged by activity time
        base = group + clauses
        if after:  # strictly older rows, then the rows of the same moment that sort after the cursor's name
            queries = [base + [["last_activity_at", "<", to_site(after[0])]],
                       base + [["last_activity_at", "=", to_site(after[0])], ["name", "<", after[1]]]]
        else:
            queries = [base]
        for query in queries:
            found += frappe.get_all("Sales Conversation", filters=query, fields=LIST_FIELDS,
                                    order_by="last_activity_at desc, name desc", limit=limit + 1)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)

    def key(row):
        return (as_utc(row.last_activity_at) or epoch, row.name)

    found.sort(key=key, reverse=True)
    if after:
        found = [r for r in found if key(r) < (after[0], after[1])]
    page, more = found[:limit], len(found) > limit
    return _rows(company, ctx, page), (_encode_cursor(page[-1]) if more and page else None), counts_


def _rows(company: str, ctx: UserCtx, page: list) -> list[ConversationRow]:
    import frappe

    inbox_ids = sorted({r.inbox for r in page if r.inbox})
    inboxes = {r.name: r.channel_type for r in frappe.get_all(
        "Conv Inbox", filters={"name": ["in", inbox_ids or [""]], "company": company}, fields=["name", "channel_type"],
        limit=500)}
    prospect_ids = sorted({r.prospect for r in page if r.prospect})
    names = {r.name: r.business_name for r in frappe.get_all(
        "Sales Prospect", filters={"name": ["in", prospect_ids or [""]], "company": company},
        fields=["name", "business_name"], limit=500)}
    states = {r.conversation: r.last_read_at for r in frappe.get_all(
        "Conv Read State", filters={"company": company, "user": ctx.user, "conversation": ["in", [r.name for r in page] or [""]]},
        fields=["conversation", "last_read_at"], limit=500)}
    out = []
    for r in page:
        read_at, inbound = as_utc(states.get(r.name)), as_utc(r.last_inbound_at)
        unread = int(r.unread_for_agent or 0) if (r.name not in states or (inbound and read_at and read_at < inbound)) else 0
        channel = inboxes.get(r.inbox) or "Website"
        out.append(ConversationRow(
            name=r.name, display_id=int(r.display_id or 0), inbox=r.inbox or "",
            channel=channel, contact=r.prospect or "",
            contact_name=display_title(names.get(r.prospect), r.title, channel,
                                       as_utc(r.last_activity_at) or as_utc(r.creation)), status=r.status or "Open", priority=r.priority or "None",
            assigned_to=r.assigned_to or None, team=r.team or None,
            labels=tuple(x.strip() for x in (r.labels_text or "").split(",") if x.strip()),
            last_activity_at=as_utc(r.last_activity_at) or as_utc(r.creation), preview=r.last_message_preview or "",
            unread=unread, sla_state=r.sla_state or "None", waiting_since=as_utc(r.waiting_since),
            ai_mode=r.ai_mode or "Company default"))
    return out


def counts(company: str, ctx: UserCtx) -> dict[str, int]:
    """Counts for the three tabs and each inbox (Open and Pending only), over what ``ctx`` may see."""
    import frappe

    from reckon_sales_agent.conversations import permissions

    if ctx.company != company:
        raise PermissionDenied(permissions.DENIED)
    base: list[list] = [["status", "in", list(ACTIVE_STATUSES)], *not_erased_clause()]
    if _supports_soft_delete():
        base.append(["deleted_on", "is", "not set"])
    out = {"mine": 0, "unassigned": 0, "all": 0, "waiting": 0}
    per_inbox: dict[str, int] = {}
    for group in permissions.groups_for(ctx):  # disjoint groups, so the sums are exact
        out["all"] += frappe.db.count("Sales Conversation", group + base)
        out["waiting"] += frappe.db.count("Sales Conversation", group + base + [["waiting_since", "is", "set"]])
        out["mine"] += frappe.db.count("Sales Conversation", group + base + [["assigned_to", "=", ctx.user]])
        out["unassigned"] += frappe.db.count("Sales Conversation", group + base + [["assigned_to", "is", "not set"]])
        for inbox in ctx.inboxes:
            per_inbox[inbox] = per_inbox.get(inbox, 0) + frappe.db.count(
                "Sales Conversation", group + base + [["inbox", "=", inbox]])
    out.update({f"inbox:{k}": v for k, v in per_inbox.items()})
    return out


# --------------------------------------------------------------------------- creating and reopening


def _display_id(company: str) -> int:
    import frappe

    top = frappe.get_all("Sales Conversation", filters={"company": company}, fields=["display_id"],
                         order_by="display_id desc", limit=1)
    return int(top[0].display_id or 0) + 1 if top else 1


def find_or_open(company: str, inbox: str, contact: str, thread_ref: str, channel: ChannelType,
                 now: datetime) -> tuple[str, bool, bool]:
    """(conversation, created, reopened). Under the Company lock so two messages at once make one conversation."""
    import frappe

    own(company, "Conv Inbox", inbox)
    _company_lock(company)
    filters = {"company": company, "inbox": inbox, "prospect": contact, "source_channel_ref": thread_ref}
    if _supports_soft_delete():
        filters["deleted_on"] = ["is", "not set"]
    latest = frappe.get_all("Sales Conversation", filters=filters, fields=["name", "status", "resolved_on"],
                            order_by="creation desc", limit=1)
    now_site = to_site(now)
    if latest:
        row = latest[0]
        if row.status != "Resolved":
            return row.name, False, False
        window = int(frappe.db.get_value("Conv Inbox", inbox, "reopen_window_hours") or 72)
        resolved = as_utc(row.resolved_on)
        if resolved and as_utc(now) - resolved <= timedelta(hours=window):
            frappe.db.set_value("Sales Conversation", row.name, {"status": "Open", "resolved_on": None,
                                                                  "resolved_by": None, "csat_state": "None"})
            return row.name, False, True
    team = frappe.db.get_value("Conv Inbox", inbox, "default_team")
    title = frappe.db.get_value("Sales Prospect", contact, "business_name") or "Conversation"
    doc = frappe.get_doc({
        "doctype": "Sales Conversation", "company": company, "prospect": contact, "inbox": inbox, "title": title[:140],
        "status": "Open", "priority": "None", "team": team or None, "display_id": _display_id(company),
        "source_channel_ref": thread_ref[:140], "last_channel": MESSAGE_CHANNEL.get(channel, "Web Chat"),
        "last_activity_at": now_site, "ai_mode": "Company default", "sla_state": "None", "csat_state": "None",
        "unread_for_agent": 0}).insert(ignore_permissions=True)
    return doc.name, True, False


def open_or_create(company: str, inbox: str, contact: str, thread_ref: str, channel: ChannelType,
                   now: datetime) -> tuple[str, bool]:
    name, created, _reopened = find_or_open(company, inbox, contact, thread_ref, channel, now)
    return name, created


# --------------------------------------------------------------------------- changes


def _conv(company: str, conversation: str):
    return own(company, "Sales Conversation", conversation,
               ["name", "inbox", "status", "priority", "assigned_to", "team", "prospect", "resolved_on",
                "first_reply_at", "snoozed_until", "csat_state", "sla_first_response_due", "sla_resolution_due",
                "sla_policy"])


def hand_back(company: str, conversation: str, actor: str) -> None:
    """A person gives a handed-over conversation back to the assistant: it answers the customer's next message again."""
    import frappe

    authorize(company, actor, "set_status", conversation)
    conv = _conv(company, conversation)
    if own(company, "Sales Conversation", conversation, ["ai_mode"]).get("ai_mode") != "Human only":
        return
    frappe.db.set_value("Sales Conversation", conversation, {"ai_mode": "Company default", "handoff_reason": None})
    label = frappe.db.get_value("Conv Label", {"company": company, "title": "needs-human"}, "name")
    if label:
        remove_label(company, conversation, label, actor)
    audit(company, conversation, "assistant_resumed", actor, actor_type_of(actor))
    _activity(company, conversation, "Given back to the assistant", actor)
    _after_change(company, conversation, conv.inbox)


def set_status(company: str, conversation: str, status: Status, actor: str, until: datetime | None = None) -> None:
    import frappe

    from reckon_sales_agent.conversations import csat, sla

    if status not in STATUSES:
        raise ValidationFailed("Choose Open, Pending, Snoozed or Resolved.")
    authorize(company, actor, "set_status", conversation)
    conv = _conv(company, conversation)
    now = utcnow()
    updates: dict[str, Any] = {"status": status}
    if status == "Snoozed":
        until = as_utc(until) if until else None
        if until is None or until <= now:
            raise ValidationFailed("Choose a time in the future for the snooze.")
        if until - now > MAX_SNOOZE:
            raise ValidationFailed("A conversation can be snoozed for up to 90 days.")
        updates["snoozed_until"] = to_site(until)
    else:
        updates["snoozed_until"] = None
    if conv.status == status and status != "Snoozed":
        return
    if status == "Resolved":
        updates.update({"resolved_on": to_site(now), "waiting_since": None, "resolved_by": _resolved_by(actor)})
    elif conv.status == "Resolved":
        updates.update({"resolved_on": None, "resolved_by": None})
    was_paused, now_paused = conv.status in sla.PAUSED_STATUSES, status in sla.PAUSED_STATUSES
    frappe.db.set_value("Sales Conversation", conversation, updates)
    if now_paused and not was_paused:
        audit(company, conversation, "sla_paused", actor, actor_type_of(actor), {"at": iso(now)})
    elif was_paused and not now_paused:
        _resume_sla(company, conversation, now)
    audit(company, conversation, "status_changed", actor, actor_type_of(actor), {"from": conv.status, "to": status})
    _activity(company, conversation, f"Status changed to {status}" + (f" by {_full_name(actor)}" if _is_person(actor) else ""),
              actor)
    event = "Conversation reopened" if conv.status == "Resolved" and status != "Resolved" else "Conversation updated"
    if status == "Resolved":
        try:
            csat.request(company, conversation)
        except Exception:  # a survey problem never blocks resolving
            frappe.log_error(title="CSAT request failed", message=f"conversation {conversation}")
    _after_change(company, conversation, conv.inbox, event)


def _resolved_by(actor: str | None) -> str:
    """Who closed it, for reports: a rule, the assistant, a person, or the system (an automatic timeout)."""
    kind = actor_type_of(actor)
    return {"Rule": "Rule", "Assistant": "Assistant", "System": "Timeout"}.get(kind, "Person")


def _resume_sla(company: str, conversation: str, now: datetime) -> None:
    """Move the due times later by the time the clocks were paused."""
    import frappe

    from reckon_sales_agent.conversations import sla
    from reckon_sales_agent.conversations.types import Deadlines

    events = frappe.get_all("Conv Audit Event", filters={"company": company, "conversation": conversation,
                                                         "event": "sla_paused"},
                            fields=["detail_json"], order_by="creation desc", limit=1)
    if not events:
        return
    try:
        paused_at = as_utc(json.loads(events[0].detail_json or "{}").get("at"))
    except (ValueError, TypeError):
        return
    if not paused_at:
        return
    row = frappe.db.get_value("Sales Conversation", conversation, ["sla_first_response_due", "sla_resolution_due"],
                              as_dict=True)
    shifted = sla.shift_deadlines(Deadlines(as_utc(row.sla_first_response_due), as_utc(row.sla_resolution_due)),
                                  now - paused_at)
    frappe.db.set_value("Sales Conversation", conversation, {
        "sla_first_response_due": to_site(shifted.first_response_due), "sla_resolution_due": to_site(shifted.resolution_due)})
    frappe.get_doc({"doctype": "Conv Audit Event", "company": company, "conversation": conversation,
                    "event": "sla_resumed", "actor_type": "System", "detail_json": "{}"}).insert(ignore_permissions=True)


def set_priority(company: str, conversation: str, priority: Priority, actor: str) -> None:
    import frappe

    if priority not in PRIORITIES:
        raise ValidationFailed("Choose None, Low, Medium, High or Urgent.")
    authorize(company, actor, "set_priority", conversation)
    conv = _conv(company, conversation)
    if (conv.priority or "None") == priority:
        return
    frappe.db.set_value("Sales Conversation", conversation, "priority", priority)
    audit(company, conversation, "priority_changed", actor, actor_type_of(actor),
          {"from": conv.priority or "None", "to": priority})
    _activity(company, conversation, f"Priority changed to {priority}", actor)
    _after_change(company, conversation, conv.inbox)


def assign(company: str, conversation: str, actor: str, user: str | None, team: str | None = None) -> None:
    authorize(company, actor, "assign", conversation)
    assign_internal(company, conversation, actor, user, team)


def assign_internal(company: str, conversation: str, actor: str, user: str | None, team: str | None,
                    auto: bool = False, keep_user: bool = False, tell_team: bool = True) -> None:
    """Assign without the permission check (callers did it); still checks Company, membership and inbox access.

    The person is told, or the team's people when nobody in it has the chat yet (``tell_team=False``: the caller tells them)."""
    import frappe

    from reckon_sales_agent.conversations import notify, permissions

    conv = _conv(company, conversation)
    updates: dict[str, Any] = {}
    if team:
        own(company, "Conv Team", team)
        updates["team"] = team
    if user:
        if not frappe.db.exists("Tenant User Assignment", {"company": company, "user": user, "active": 1}) or \
                not frappe.db.get_value("User", user, "enabled"):
            raise ValidationFailed("That person is not part of this Company.")
        ctx = permissions.user_ctx(user)
        if ctx.role not in ("admin", "manager") and conv.inbox not in ctx.inboxes:
            raise ValidationFailed("That person does not have access to this inbox.")
        if ctx.role == "viewer":
            raise ValidationFailed("A viewer cannot take a conversation.")
        updates["assigned_to"] = user
    elif not keep_user:
        updates["assigned_to"] = None
    if not updates or (updates.get("assigned_to", conv.assigned_to) == conv.assigned_to
                       and updates.get("team", conv.team) == conv.team):
        return
    frappe.db.set_value("Sales Conversation", conversation, updates)
    audit(company, conversation, "assigned_auto" if auto else "assigned", actor, actor_type_of(actor),
          {"user": user, "team": team, "inbox": conv.inbox})
    if user:
        _activity(company, conversation, f"Assigned to {_full_name(user)}", actor)
        if user != actor:
            notify.notify(company, user, "assigned", conversation, "A conversation was assigned to you")
    elif team:
        _activity(company, conversation, "Assigned to a team", actor)
        if tell_team and not updates.get("assigned_to", conv.assigned_to):
            for member in _team_users(team):
                if member != actor:
                    notify.notify(company, member, "assigned", conversation, "A conversation was assigned to your team")
    else:
        _activity(company, conversation, "Unassigned", actor)
    _publish(company, conversation, conv.inbox, "assignment_changed")
    _after_change(company, conversation, conv.inbox)


def _label_titles(company: str, conversation: str) -> list[str]:
    import frappe

    ids = frappe.get_all("Conv Conversation Label", filters={"company": company, "conversation": conversation},
                         pluck="label", limit=100)
    return sorted({frappe.db.get_value("Conv Label", i, "title") or i for i in ids})


def add_label(company: str, conversation: str, label: str, actor: str) -> None:
    import frappe

    authorize(company, actor, "label", conversation)
    conv = _conv(company, conversation)
    own(company, "Conv Label", label)
    if frappe.db.exists("Conv Conversation Label", {"company": company, "conversation": conversation, "label": label}):
        return
    doc = frappe.get_doc({"doctype": "Conv Conversation Label", "company": company, "conversation": conversation,
                          "label": label}).insert(ignore_permissions=True)
    same = frappe.get_all("Conv Conversation Label", filters={"company": company, "conversation": conversation,
                                                              "label": label}, pluck="name", order_by="creation asc, name asc")
    if len(same) > 1 and same[0] != doc.name:  # two requests raced: keep the first (uniqueness is kept here, not by an index)
        frappe.delete_doc("Conv Conversation Label", doc.name, force=True, ignore_permissions=True)
        return
    frappe.db.set_value("Sales Conversation", conversation, "labels_text", ", ".join(_label_titles(company, conversation)))
    title = frappe.db.get_value("Conv Label", label, "title") or label
    audit(company, conversation, "label_added", actor, actor_type_of(actor), {"label": label})
    _activity(company, conversation, f"Label added: {title}", actor)
    _after_change(company, conversation, conv.inbox)


def remove_label(company: str, conversation: str, label: str, actor: str) -> None:
    import frappe

    authorize(company, actor, "label", conversation)
    conv = _conv(company, conversation)
    rows = frappe.get_all("Conv Conversation Label", filters={"company": company, "conversation": conversation,
                                                              "label": label}, pluck="name")
    if not rows:
        return
    for name in rows:
        frappe.delete_doc("Conv Conversation Label", name, force=True, ignore_permissions=True)
    frappe.db.set_value("Sales Conversation", conversation, "labels_text", ", ".join(_label_titles(company, conversation)))
    title = frappe.db.get_value("Conv Label", label, "title") or label
    audit(company, conversation, "label_removed", actor, actor_type_of(actor), {"label": label})
    _activity(company, conversation, f"Label removed: {title}", actor)
    _after_change(company, conversation, conv.inbox)


def mark_read(company: str, conversation: str, user: str) -> None:
    import frappe

    authorize(company, user, "view", conversation)
    conv = _conv(company, conversation)
    now = to_site(utcnow())
    name = frappe.db.get_value("Conv Read State", {"company": company, "conversation": conversation, "user": user})
    if name:
        frappe.db.set_value("Conv Read State", name, "last_read_at", now)
    else:
        frappe.get_doc({"doctype": "Conv Read State", "company": company, "conversation": conversation, "user": user,
                        "last_read_at": now}).insert(ignore_permissions=True)
    if user == conv.assigned_to or not conv.assigned_to:
        frappe.db.set_value("Sales Conversation", conversation, "unread_for_agent", 0, update_modified=False)
    _publish(company, conversation, conv.inbox, "unread")


def mark_unread(company: str, conversation: str, user: str) -> None:
    import frappe

    authorize(company, user, "view", conversation)
    conv = _conv(company, conversation)
    name = frappe.db.get_value("Conv Read State", {"company": company, "conversation": conversation, "user": user})
    old = datetime(1970, 1, 1)
    if name:
        frappe.db.set_value("Conv Read State", name, "last_read_at", old)
    else:
        frappe.get_doc({"doctype": "Conv Read State", "company": company, "conversation": conversation, "user": user,
                        "last_read_at": old}).insert(ignore_permissions=True)
    if not int(frappe.db.get_value("Sales Conversation", conversation, "unread_for_agent") or 0):
        frappe.db.set_value("Sales Conversation", conversation, "unread_for_agent", 1, update_modified=False)
    _publish(company, conversation, conv.inbox, "unread")


def wake_snoozed(now: datetime | None = None) -> int:
    """Cron (every 5 minutes): snoozed conversations whose time has come become Open again."""
    import frappe

    now = as_utc(now) if now else utcnow()
    rows = frappe.get_all("Sales Conversation", filters=[["status", "=", "Snoozed"], ["snoozed_until", "is", "set"], ["snoozed_until", "<=", to_site(now)]],
                          fields=["name", "company"], limit=2000)
    woken = 0
    for row in rows:
        try:
            set_status(row.company, row.name, "Open", "system")
            woken += 1
        except Exception:
            frappe.log_error(title="Waking a snoozed conversation failed", message=f"conversation {row.name}")
    return woken


# --------------------------------------------------------------------------- helpers rules and intake use


def _team_users(team: str) -> list[str]:
    import frappe

    return frappe.get_all("Conv Team Member", filters={"parent": team, "parenttype": "Conv Team"}, pluck="user", limit=200)


def notify_team(company: str, conversation: str, team: str, message: str, email: str | None = None) -> None:
    from reckon_sales_agent.conversations import notify

    own(company, "Conv Team", team)
    for user in _team_users(team):
        notify.notify(company, user, "team", conversation, message, email=email)


def send_webhook(company: str, conversation: str, subscription: str) -> None:
    """Rule action: ask the Company's own webhook subscription to deliver a conversation event (ids only, queued)."""
    import json

    import frappe

    row = own(company, "Sales Webhook Subscription", subscription, ["name", "active"])
    audit(company, conversation, "webhook_requested", "rule", "Rule", {"subscription": subscription})
    if not row.active:
        return
    frappe.enqueue("reckon_sales_agent.campaigns.webhook_service.deliver", queue="short", enqueue_after_commit=True,
                   subscription=subscription, hook_event="conversation.rule",
                   payload=json.dumps({"conversation": conversation}))


def request_assistant(company: str, conversation: str, message: str | None = None) -> None:
    """Ask the support assistant (CA4) to look at the latest customer message; never blocks the caller."""
    import frappe

    own(company, "Sales Conversation", conversation)
    if message is None:
        found = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": conversation,
                                                              "message_type": "Incoming"}, pluck="name",
                               order_by="creation desc", limit=1)
        message = found[0] if found else None
    if not message:
        return
    try:
        from reckon_sales_agent import job_guard

        # May be called from a public widget or channel request (Guest): queue as the system with the Company found on the server.
        job_guard.enqueue_for_company("reckon_sales_agent.conversations.assistant.usage.run_for_message", company,
                                      frappe=frappe, queue="default", job_id=f"conv-ai:{conversation}", deduplicate=True,
                                      enqueue_after_commit=True, conversation=conversation, message=message)
    except Exception:
        frappe.log_error(title="Could not queue the support assistant", message=f"conversation {conversation}")


# --------------------------------------------------------------------------- delete, erase, export


def delete(company: str, conversation: str, actor: str) -> None:
    """Soft delete: hidden from every list at once, removed for good by the retention job after 14 days."""
    import frappe

    authorize(company, actor, "delete", conversation)
    conv = _conv(company, conversation)
    if not _supports_soft_delete():
        raise ValidationFailed("Deleting conversations needs a system update first. Ask your administrator.")
    frappe.db.set_value("Sales Conversation", conversation, "deleted_on", to_site(utcnow()))
    audit(company, conversation, "deleted", actor, actor_type_of(actor), {})
    from reckon_sales_agent.usage import log_activity

    log_activity(company, "conversation_deleted", frappe.get_doc("Sales Conversation", conversation),
                 "A conversation was deleted", actor_type="user")
    _publish(company, conversation, conv.inbox)


def _drive_ids(rows) -> list[str]:
    out = []
    for row in rows:
        try:
            out += [str(a.get("drive_file_id")) for a in json.loads(row.attachments_json or "[]") if a.get("drive_file_id")]
        except (ValueError, TypeError, AttributeError):
            continue
    return out


def _erase_drive_files(company: str, ids: list[str]) -> int:
    """Ask the Drive module to remove the files; returns how many it confirmed (0 when it has no such call yet)."""
    import importlib

    try:
        trash = importlib.import_module("reckon_sales_agent.storage.service").trash_file
    except (ImportError, AttributeError):
        return 0
    done = 0
    for file_id in ids:
        try:
            trash(company, file_id)
            done += 1
        except Exception:  # Drive down: the ids stay in the audit row so the erase can be finished
            continue
    return done


def erase_contact(company: str, prospect: str, actor: str) -> dict:
    """Privacy erase: messages, notes, surveys, read states, sessions and AI answers go; stubs stay, anonymised."""
    import frappe

    authorize(company, actor, "erase_contact")
    own(company, "Sales Prospect", prospect)
    conversations = frappe.get_all("Sales Conversation", filters={"company": company, "prospect": prospect}, pluck="name",
                                   limit=100000)
    msgs = frappe.get_all("Sales Chat Message", filters={"company": company, "prospect": prospect},
                          fields=["name", "attachments_json"], limit=100000)
    msg_names = {m.name for m in msgs}
    if conversations:
        for extra in frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": ["in", conversations]},
                                    fields=["name", "attachments_json"], limit=100000):
            if extra.name not in msg_names:
                msgs.append(extra)
                msg_names.add(extra.name)
    drive_ids = _drive_ids(msgs)
    counts_ = {"messages": 0, "notes": 0, "surveys": 0, "read_states": 0, "ai_answers": 0, "sessions": 0, "labels": 0,
               "conversations_anonymised": len(conversations)}

    def drop(doctype: str, filters: dict, key: str) -> None:
        for name in frappe.get_all(doctype, filters=filters, pluck="name", limit=100000):
            frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
            counts_[key] += 1

    sessions = [s for s in (frappe.db.get_value("Sales Conversation", c, "visitor_session") for c in conversations) if s]
    if conversations:
        drop("Conv AI Answer", {"company": company, "conversation": ["in", conversations]}, "ai_answers")
        drop("Conv CSAT", {"company": company, "conversation": ["in", conversations]}, "surveys")
        drop("Conv Read State", {"company": company, "conversation": ["in", conversations]}, "read_states")
        drop("Conv Conversation Label", {"company": company, "conversation": ["in", conversations]}, "labels")
    for name in sorted(msg_names):  # the AI answer rows link to messages, so they went first
        frappe.delete_doc("Sales Chat Message", name, force=True, ignore_permissions=True)
        counts_["messages"] += 1
    drop("Conv Contact Note", {"company": company, "prospect": prospect}, "notes")
    if sessions and frappe.db.exists("DocType", "Conv Visitor Session"):
        drop("Conv Visitor Session", {"company": company, "name": ["in", sessions]}, "sessions")
    for conv in conversations:
        frappe.db.set_value("Sales Conversation", conv, {
            "title": ERASED_TITLE, "last_message_preview": "", "source_channel_ref": None, "visitor_session": None,
            "handoff_reason": None, "labels_text": None, "unread_for_agent": 0,
            # the explicit mark that hides the stub; resolved and not waiting, so nothing counts it as work
            "erased": 1, "status": "Resolved", "waiting_since": None})
    profile = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect})
    if profile:
        frappe.db.set_value("Conv Contact Profile", profile, {"attributes_json": "{}", "preferred_language": None,
                                                              "block_reason": None,
                                                              "anonymised_at": to_site(utcnow())})
    counts_["drive_files_removed"] = _erase_drive_files(company, drive_ids)
    counts_["drive_files_pending"] = len(drive_ids) - counts_["drive_files_removed"]
    audit(company, None, "contact_erased", actor, actor_type_of(actor), {"counts": counts_})  # no personal data
    from reckon_sales_agent.usage import log_activity

    log_activity(company, "contact_erased", None, "A contact's conversation data was erased", actor_type="user")
    return counts_


def export_contact(company: str, prospect: str, actor: str) -> dict:
    """Everything the desk holds about one contact, as JSON-ready data (customer-facing messages, not private notes)."""
    import frappe

    authorize(company, actor, "export")
    own(company, "Sales Prospect", prospect)
    convs = frappe.get_all("Sales Conversation", filters={"company": company, "prospect": prospect},
                           fields=["name", "display_id", "status", "priority", "inbox", "creation", "resolved_on"], limit=5000)
    data = {"prospect": prospect, "conversations": [], "profile": None, "notes": [], "surveys": []}
    for conv in convs:
        rows = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": conv.name,
                                                             "message_type": ["in", ["Incoming", "Outgoing"]]},
                              fields=["message_type", "sender_type", "sent_at", "body_text", "text", "delivery_status"],
                              order_by="creation asc", limit=20000)
        data["conversations"].append({"id": conv.name, "number": conv.display_id, "status": conv.status,
                                      "created": iso(conv.creation), "resolved": iso(conv.resolved_on),
                                      "messages": [{"type": r.message_type, "from": r.sender_type, "at": iso(r.sent_at),
                                                    "text": r.body_text or r.text or ""} for r in rows]})
    profile = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect},
                                  ["attributes_json", "consent_state", "consent_at", "preferred_language"], as_dict=True)
    if profile:
        data["profile"] = {"attributes": profile.attributes_json, "consent": profile.consent_state,
                           "consent_at": iso(profile.consent_at), "language": profile.preferred_language}
    data["notes"] = [{"note": r.note, "author": r.author, "at": iso(r.creation)} for r in frappe.get_all(
        "Conv Contact Note", filters={"company": company, "prospect": prospect}, fields=["note", "author", "creation"],
        order_by="creation asc", limit=5000)]
    ids = [c.name for c in convs]
    data["ai_answers"] = [{"question": r.question_text, "answer": r.answer_text, "at": iso(r.creation)} for r in frappe.get_all(
        "Conv AI Answer", filters={"company": company, "conversation": ["in", ids or [""]]},
        fields=["question_text", "answer_text", "creation"], order_by="creation asc", limit=5000)] if ids else []
    sessions = [s for s in (frappe.db.get_value("Sales Conversation", i, "visitor_session") for i in ids) if s]
    data["sessions"] = [{"created": iso(r.created_at), "page": r.page_url_first, "device": r.user_agent_class}
                        for r in frappe.get_all("Conv Visitor Session", filters={"company": company, "name": ["in", sessions]},
                                                fields=["created_at", "page_url_first", "user_agent_class"], limit=1000)
                        ] if sessions and frappe.db.exists("DocType", "Conv Visitor Session") else []
    data["excluded"] = ["IP address hashes, session tokens and survey tokens (security data, not the contact's own)"]
    data["surveys"] = [{"rating": r.rating, "answered_at": iso(r.answered_at)} for r in frappe.get_all(
        "Conv CSAT", filters={"company": company, "prospect": prospect, "rating": [">", 0]},
        fields=["rating", "answered_at"], limit=1000)]
    audit(company, None, "contact_exported", actor, actor_type_of(actor), {
        "conversations": len(convs), "notes": len(data["notes"]), "ai_answers": len(data["ai_answers"]),
        "sessions": len(data["sessions"])})
    return data


# --------------------------------------------------------------------------- generic settings records (labels, teams, ...)


def config_list(company: str, doctype: str, fields: list[str], extra: dict | None = None, limit: int = 500,
                order_by: str = "creation asc") -> list[dict]:
    import frappe

    return [dict(r) for r in frappe.get_all(doctype, filters={"company": company, **(extra or {})}, fields=fields,
                                            order_by=order_by, limit=limit)]


def config_save(company: str, actor: str, doctype: str, data: dict, fields: tuple[str, ...], name: str | None = None,
                children: dict[str, list[dict]] | None = None, action: str = "manage_config") -> str:
    """Create or update one settings record of ``company``. Only ``fields`` are read from ``data``; the Company is
    never taken from it. ``children`` replaces child tables. The caller validates the values first."""
    import frappe

    authorize(company, actor, action)
    values = {k: data[k] for k in fields if k in data}
    if name:
        own(company, doctype, name)
        doc = frappe.get_doc(doctype, name)
        doc.update(values)
    else:
        doc = frappe.get_doc({"doctype": doctype, "company": company, **values})
    for table, rows in (children or {}).items():
        doc.set(table, rows)
    doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)
    audit(company, None, "config_saved", actor, actor_type_of(actor), {"doctype": doctype, "name": doc.name})
    return doc.name


def config_delete(company: str, actor: str, doctype: str, name: str, action: str = "manage_config") -> None:
    import frappe

    authorize(company, actor, action)
    own(company, doctype, name)
    frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
    audit(company, None, "config_deleted", actor, actor_type_of(actor), {"doctype": doctype, "name": name})


def unique_title(company: str, doctype: str, field: str, value: str, name: str | None = None) -> None:
    """Uniqueness per Company kept in code (a database unique index would be site-wide): checked under the Company lock."""
    import frappe

    _company_lock(company)
    clash = frappe.get_all(doctype, filters={"company": company, field: value}, pluck="name", limit=2)
    if any(c != name for c in clash):
        raise ValidationFailed("That name is already used. Choose another.")


def ensure_unique(doc, fields: tuple[str, ...], message: str) -> None:
    """Keep a (Company + fields) uniqueness in code, under the Company lock (the schema has no unique index for it)."""
    import frappe

    if not doc.get("company"):
        return
    _company_lock(doc.company)
    filters = {"company": doc.company, **{f: doc.get(f) for f in fields}}
    if any(row != doc.name for row in frappe.get_all(doc.doctype, filters=filters, pluck="name", limit=2)):
        frappe.throw(message, frappe.DuplicateEntryError)
