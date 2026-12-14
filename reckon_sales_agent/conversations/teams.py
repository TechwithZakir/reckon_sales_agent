"""Teams and team membership helpers. Owner: CA1."""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import service


def _members(company: str, users: list) -> list[dict]:
    import frappe

    wanted = sorted({str(u) for u in (users or [])})
    if len(wanted) > 200:
        raise ValidationFailed("A team can have up to 200 people.")
    belongs = set(frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1, "user": ["in", wanted or [""]]},
                                 pluck="user"))
    if set(wanted) - belongs:
        raise ValidationFailed("Everyone in a team must be part of this Company.")
    return [{"user": u} for u in wanted]


def list_teams(company: str) -> list[dict]:
    import frappe

    out = service.config_list(company, "Conv Team", ["name", "title", "description", "allow_auto_assign"], order_by="title asc")
    for row in out:
        row["members"] = frappe.get_all("Conv Team Member", filters={"parent": row["name"], "parenttype": "Conv Team"},
                                        pluck="user", limit=500)
    return out


def save_team(company: str, actor: str, data: dict, name: str | None = None) -> str:
    title = " ".join(str(data.get("title") or "").split())
    if not title or len(title) > 60:
        raise ValidationFailed("Give the team a name (up to 60 characters).")
    values = {"title": title, "description": str(data.get("description") or "")[:300],
              "allow_auto_assign": 1 if data.get("allow_auto_assign") else 0}
    service.authorize(company, actor, "manage_config")
    service.unique_title(company, "Conv Team", "title", title, name)
    return service.config_save(company, actor, "Conv Team", values, tuple(values), name,
                               children={"members": _members(company, data.get("members") or [])})


def delete_team(company: str, actor: str, name: str) -> None:
    import frappe

    service.authorize(company, actor, "manage_config")
    service.own(company, "Conv Team", name)
    for table in ("Sales Conversation", "Conv Inbox"):
        field = "team" if table == "Sales Conversation" else "default_team"
        for row in frappe.get_all(table, filters={"company": company, field: name}, pluck="name", limit=100000):
            frappe.db.set_value(table, row, field, None, update_modified=False)
    service.config_delete(company, actor, "Conv Team", name)
