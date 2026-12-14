"""Saved views (folders): filters validated against service.validate_filters. Owner: CA1."""

from __future__ import annotations

import json

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import service


def list_views(company: str, user: str) -> list[dict]:
    out = []
    for row in service.config_list(company, "Conv Saved View", ["name", "title", "owner_user", "shared", "filters_json"],
                                   order_by="title asc"):
        if row["shared"] or row["owner_user"] == user:
            try:
                row["filters"] = json.loads(row.pop("filters_json") or "{}")
            except ValueError:
                row["filters"] = {}
            out.append(row)
    return out


def save_view(company: str, actor: str, data: dict, name: str | None = None) -> str:
    title = " ".join(str(data.get("title") or "").split())
    if not title or len(title) > 60:
        raise ValidationFailed("Give the folder a name (up to 60 characters).")
    filters = data.get("filters") or {}
    service.validate_filters(filters)  # unknown fields and bad values are refused here, not later
    shared = bool(data.get("shared"))
    service.authorize(company, actor, "manage_config" if shared else "view")
    if name:
        row = service.own(company, "Conv Saved View", name, ["owner_user", "shared"])
        if row.shared:
            service.authorize(company, actor, "manage_config")
        elif row.owner_user != actor:
            raise service.PermissionDenied("You do not have permission to do this.")
    values = {"title": title, "owner_user": actor, "shared": 1 if shared else 0,
              "filters_json": json.dumps(filters, sort_keys=True)[:4000]}
    return service.config_save(company, actor, "Conv Saved View", values, tuple(values), name,
                               action="manage_config" if shared else "view")


def delete_view(company: str, actor: str, name: str) -> None:
    row = service.own(company, "Conv Saved View", name, ["owner_user", "shared"])
    if row.owner_user == actor and not row.shared:
        service.config_delete(company, actor, "Conv Saved View", name, action="view")
        return
    service.config_delete(company, actor, "Conv Saved View", name)
