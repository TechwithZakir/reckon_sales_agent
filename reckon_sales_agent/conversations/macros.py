"""Macro records (one-click action lists); running them is rules.run_macro. Owner: CA1."""

from __future__ import annotations

import json

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import rules, service


def list_macros(company: str, user: str) -> list[dict]:
    import frappe

    out = []
    for row in service.config_list(company, "Conv Macro", ["name", "title", "visibility", "owner_user"], order_by="title asc"):
        if row["visibility"] == "Personal" and row["owner_user"] != user:
            continue
        row["actions"] = [{"action": a.action, "params": json.loads(a.params_json or "{}")} for a in frappe.get_all(
            "Conv Action", filters={"parent": row["name"], "parenttype": "Conv Macro"}, fields=["action", "params_json"],
            order_by="idx asc", limit=30)]
        out.append(row)
    return out


def clean_actions(actions: list) -> list[dict]:
    if not isinstance(actions, list) or not 1 <= len(actions) <= 10:
        raise ValidationFailed("Add between 1 and 10 actions.")
    out = []
    for item in actions:
        params = rules.validate_action(str((item or {}).get("action") or ""), (item or {}).get("params") or {})
        out.append({"action": item["action"], "params_json": json.dumps(params, sort_keys=True)})
    return out


def save_macro(company: str, actor: str, data: dict, name: str | None = None) -> str:
    title = " ".join(str(data.get("title") or "").split())
    visibility = data.get("visibility") or "Personal"
    if not title or len(title) > 60 or visibility not in ("Company", "Personal"):
        raise ValidationFailed("Give the macro a name (up to 60 characters).")
    action = "reply" if visibility == "Personal" else "manage_config"
    service.authorize(company, actor, action)
    if name:
        existing = service.own(company, "Conv Macro", name, ["visibility", "owner_user"])
        if existing.visibility == "Personal" and existing.owner_user != actor:
            raise service.PermissionDenied("You do not have permission to do this.")
    values = {"title": title, "visibility": visibility, "owner_user": actor if visibility == "Personal" else None}
    return service.config_save(company, actor, "Conv Macro", values, tuple(values), name,
                               children={"actions": clean_actions(data.get("actions"))}, action=action)


def delete_macro(company: str, actor: str, name: str) -> None:
    row = service.own(company, "Conv Macro", name, ["visibility", "owner_user"])
    if row.visibility == "Personal" and row.owner_user == actor:
        service.config_delete(company, actor, "Conv Macro", name, action="reply")
        return
    service.config_delete(company, actor, "Conv Macro", name)
