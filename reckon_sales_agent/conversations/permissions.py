"""Who may see and do what: a pure visibility core plus the Frappe permission hooks. Owner: CA1.

Roles (design 13): admin and manager see every conversation of their Company; agent and viewer see what the inbox's
``visibility_mode`` allows. Viewer is read-only. Platform staff work inside one Company at a time and are treated as admin.

One source of truth: ``visibility_groups`` returns the allowed conversations as a short list of AND-groups (each group
is a list of Frappe filters); a conversation is visible when any group matches. ``service.list_rows`` runs one query per
group (so a list is paged and counted in the database), ``permission_query_conditions`` turns the same groups into SQL
with escaped values, and ``can_view`` is the same rule on one row. The matrix test proves the three agree.

To make Desk lists, exports and report queries obey it, the lead points two lines in ``hooks.py`` at this module
(see docs/conversation-agent/ca1-notes.md, section "Lead requests").
"""

from __future__ import annotations

import re

from reckon_sales_agent.contracts.errors import PermissionDenied
from reckon_sales_agent.conversations.types import (
    ACTION_NAMES,
    ConversationFacts,
    ListFilter,
    UserCtx,
)

ACTIONS = ACTION_NAMES
CONVERSATION_ACTIONS = frozenset({"view", "reply", "note", "assign", "set_status", "set_priority", "label", "delete",
                                  "erase_contact"})
_AGENT_ACTIONS = frozenset({"view", "reply", "note", "assign", "set_status", "set_priority", "label", "view_reports"})
_VIEWER_ACTIONS = frozenset({"view", "view_reports"})
_ROLE_ACTIONS: dict[str, frozenset[str]] = {
    "admin": frozenset(ACTIONS),
    "manager": frozenset(ACTIONS) - {"enable_auto_reply"},
    "agent": _AGENT_ACTIONS,
    "viewer": _VIEWER_ACTIONS,
}
READ_PTYPES = frozenset({"read", "select", "print", "report"})
CONVERSATION_DOCTYPES = ("Sales Conversation", "Sales Chat Message")
_FIELD = re.compile(r"^[a-z_][a-z0-9_]*$")
DENIED = "You do not have permission to do this."


# --------------------------------------------------------------------------- pure core


def can_view(ctx: UserCtx, facts: ConversationFacts) -> bool:
    if not ctx or not facts or facts.company != ctx.company:
        return False
    if ctx.role in ("admin", "manager"):
        return True
    if ctx.role not in ("agent", "viewer") or facts.inbox not in ctx.inboxes:
        return False
    if facts.visibility_mode == "All members":
        return True
    mine = bool(facts.assigned_to) and facts.assigned_to == ctx.user
    if facts.visibility_mode == "Assigned and team":
        return mine or not facts.assigned_to or bool(facts.team and facts.team in ctx.teams)
    return mine  # "Assigned only", and any unknown mode: closed


def can(ctx: UserCtx, action: str, facts: ConversationFacts | None = None) -> bool:
    if not ctx or action not in ACTIONS or action not in _ROLE_ACTIONS.get(ctx.role, frozenset()):
        return False
    if facts is not None:
        if facts.company != ctx.company:
            return False
        if action in CONVERSATION_ACTIONS and not can_view(ctx, facts):
            return False
    return True


def visibility_groups(ctx: UserCtx, inbox_modes: dict[str, str]) -> list[list[list]]:
    """The conversations ``ctx`` may see, as AND-groups of Frappe filters (any group matching is enough)."""
    company = ["company", "=", ctx.company]
    if ctx.role in ("admin", "manager"):
        return [[company]]
    if ctx.role not in ("agent", "viewer"):
        return []
    modes = {inbox: inbox_modes.get(inbox, "Assigned only") for inbox in ctx.inboxes}
    everyone = sorted(i for i, m in modes.items() if m == "All members")
    team_mode = sorted(i for i, m in modes.items() if m == "Assigned and team")
    assigned_to_me = sorted(i for i, m in modes.items() if m != "All members")
    groups: list[list[list]] = []
    if everyone:
        groups.append([company, ["inbox", "in", everyone]])
    if assigned_to_me:
        groups.append([company, ["inbox", "in", assigned_to_me], ["assigned_to", "=", ctx.user]])
    if team_mode and ctx.teams:
        groups.append([company, ["inbox", "in", team_mode], ["team", "in", sorted(ctx.teams)],
                       ["assigned_to", "is", "set"], ["assigned_to", "!=", ctx.user]])
    if team_mode:
        groups.append([company, ["inbox", "in", team_mode], ["assigned_to", "is", "not set"]])
    return groups


def list_filter(ctx: UserCtx) -> ListFilter:
    """A summary of ``visibility_groups`` for callers that only need the broad shape."""
    if ctx is None or ctx.role not in _ROLE_ACTIONS:
        return ListFilter(company=getattr(ctx, "company", ""), deny_all=True)
    if ctx.role in ("admin", "manager"):
        return ListFilter(company=ctx.company, all_inboxes=True, user=ctx.user)
    if not ctx.inboxes:
        return ListFilter(company=ctx.company, user=ctx.user, deny_all=True)
    return ListFilter(company=ctx.company, inboxes=tuple(ctx.inboxes), user=ctx.user, teams=tuple(ctx.teams),
                      visibility_modes=("All members", "Assigned and team", "Assigned only"))


def group_matches(group: list[list], row: dict) -> bool:
    """Evaluate one AND-group against a row (used by tests and to double-check a fetched row)."""
    for field, op, *rest in group:
        value = row.get(field)
        target = rest[0] if rest else None
        if op == "=" and value != target:
            return False
        if op == "!=" and value == target:
            return False
        if op == "in" and value not in (target or []):
            return False
        if op == "is" and target == "set" and not value:
            return False
        if op == "is" and target == "not set" and value:
            return False
    return True


def row_visible(groups: list[list[list]], row: dict) -> bool:
    return any(group_matches(group, row) for group in groups)


def groups_to_sql(groups: list[list[list]], escape, table: str = "`tabSales Conversation`") -> str:
    """SQL for the groups with every value escaped by ``escape`` (frappe.db.escape); '' means no restriction is added.

    No groups at all means nothing is visible, written as ``1=0``."""
    if not groups:
        return "1=0"
    clauses = []
    for group in groups:
        parts = []
        for field, op, *rest in group:
            if not _FIELD.match(field):
                return "1=0"
            col = f"{table}.`{field}`"
            target = rest[0] if rest else None
            if op in ("=", "!="):
                parts.append(f"{col} {op} {escape(target)}")
            elif op == "in":
                parts.append(f"{col} in ({', '.join(escape(v) for v in target)})")
            elif op == "is" and target == "set":
                parts.append(f"ifnull({col}, '') != ''")
            elif op == "is" and target == "not set":
                parts.append(f"ifnull({col}, '') = ''")
            else:
                return "1=0"
        clauses.append("(" + " and ".join(parts) + ")")
    return "(" + " or ".join(clauses) + ")"


# --------------------------------------------------------------------------- Frappe side


def _is_staff(user: str, roles: set[str]) -> bool:
    from reckon_sales_agent.constants import VENDOR_ROLES

    return user == "Administrator" or bool(roles & set(VENDOR_ROLES))


def user_ctx(user: str | None = None) -> UserCtx:
    """The caller's role, teams and inboxes, read on the server. Never trusts a browser value."""
    import frappe

    from reckon_sales_agent.constants import ADMIN_ROLE, MANAGER_ROLE, USER_ROLE, VIEWER_ROLE

    user = user or frappe.session.user
    roles = set(frappe.get_roles(user))
    staff = _is_staff(user, roles)
    if staff and user == frappe.session.user:
        from reckon_sales_agent.tenant import current_company

        company = current_company()
    else:
        company = frappe.db.get_value("Tenant User Assignment", {"user": user, "active": 1}, "company")
    if not company:
        raise PermissionDenied("You are not part of a Company.")
    if staff or ADMIN_ROLE in roles:
        role = "admin"
    elif MANAGER_ROLE in roles:
        role = "manager"
    elif USER_ROLE in roles:
        role = "agent"
    elif VIEWER_ROLE in roles:
        role = "viewer"
    else:
        raise PermissionDenied(DENIED)
    if role in ("admin", "manager"):
        inboxes = tuple(frappe.get_all("Conv Inbox", filters={"company": company}, pluck="name", limit=500))
    else:
        member_of = frappe.get_all("Conv Inbox Member", filters={"user": user, "parenttype": "Conv Inbox"},
                                   pluck="parent", limit=500)
        inboxes = tuple(frappe.get_all("Conv Inbox", filters={"name": ["in", member_of or [""]], "company": company,
                                                              "enabled": 1}, pluck="name", limit=500))
    team_rows = frappe.get_all("Conv Team Member", filters={"user": user, "parenttype": "Conv Team"}, pluck="parent",
                               limit=500)
    teams = tuple(frappe.get_all("Conv Team", filters={"name": ["in", team_rows or [""]], "company": company},
                                 pluck="name", limit=500))
    return UserCtx(user=user, company=company, role=role, teams=teams, inboxes=inboxes, is_platform_staff=staff)


def inbox_modes(company: str, inboxes: tuple[str, ...] | list[str]) -> dict[str, str]:
    import frappe

    if not inboxes:
        return {}
    rows = frappe.get_all("Conv Inbox", filters={"name": ["in", list(inboxes)], "company": company},
                          fields=["name", "visibility_mode"], limit=500)
    return {r.name: r.visibility_mode or "All members" for r in rows}


def groups_for(ctx: UserCtx) -> list[list[list]]:
    return visibility_groups(ctx, inbox_modes(ctx.company, ctx.inboxes))


def facts_for(company: str, conversation: str) -> ConversationFacts | None:
    """Facts of a conversation of ``company``; None when it does not exist in that Company."""
    import frappe

    row = frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company},
                              ["inbox", "assigned_to", "team", "status"], as_dict=True)
    if not row:
        return None
    mode = (frappe.db.get_value("Conv Inbox", row.inbox, "visibility_mode") if row.inbox else None) or "All members"
    return ConversationFacts(company=company, inbox=row.inbox or "", visibility_mode=mode,
                             assigned_to=row.assigned_to or None, team=row.team or None, status=row.status or "Open")


def assert_can(ctx: UserCtx, action: str, conversation: str | None = None) -> None:
    facts = None
    if conversation:
        facts = facts_for(ctx.company, conversation)
        if facts is None:
            raise PermissionDenied(DENIED)  # same answer for "missing" and "another Company's"
    if not can(ctx, action, facts):
        raise PermissionDenied(DENIED)


def _tenant_fn(name: str):
    import frappe

    return frappe.get_attr(f"reckon_saas_platform.tenant_security.{name}")


def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
    """Hook: the Company condition from the platform, plus per-conversation visibility for conversations and messages."""
    import frappe

    base = _tenant_fn("get_tenant_owned_query")(user, doctype) or ""
    if doctype not in CONVERSATION_DOCTYPES:
        return base
    user = user or frappe.session.user
    if _is_staff(user, set(frappe.get_roles(user))):
        return base
    try:
        ctx = user_ctx(user)
    except PermissionDenied:
        return "1=0"
    sql = groups_to_sql(groups_for(ctx), frappe.db.escape)
    if doctype == "Sales Chat Message":
        sql = f"`tabSales Chat Message`.`conversation` in (select `name` from `tabSales Conversation` where {sql})"
        if ctx.role == "viewer":
            sql += " and ifnull(`tabSales Chat Message`.`private`, 0) = 0"
    return " and ".join(f"({part})" for part in (base, sql) if part)


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    """Hook: Company check from the platform, then visibility for one conversation or message."""
    import frappe

    if _tenant_fn("has_tenant_owned_permission")(doc=doc, ptype=ptype, user=user) is False:
        return False
    doctype = getattr(doc, "doctype", None)
    if doctype not in CONVERSATION_DOCTYPES:
        return True
    user = user or frappe.session.user
    if _is_staff(user, set(frappe.get_roles(user))):
        return True
    try:
        ctx = user_ctx(user)
    except PermissionDenied:
        return False
    if ctx.role == "viewer" and ptype and ptype not in READ_PTYPES:
        return False
    if ctx.role in ("admin", "manager"):
        return doc.get("company") == ctx.company
    conversation = doc.name if doctype == "Sales Conversation" else doc.get("conversation")
    facts = facts_for(ctx.company, conversation) if conversation else None
    if facts is None:
        return False
    if doctype == "Sales Chat Message" and ctx.role == "viewer" and doc.get("private"):
        return False
    return can_view(ctx, facts)
