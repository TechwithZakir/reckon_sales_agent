"""Conversations API, settings (CA1): labels, teams, quick replies, macros, rules, hours, SLA, attributes, folders.

Writes that change the Company's setup are for admins and managers; the permission is checked inside each function of
``conversations`` (``manage_config``), not here. Own folders, own macros and own quick replies are per person.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.api_v1_conversations import (
    READ_LIMIT,
    WRITE_LIMIT,
    _company,
    _require_role,
    name_arg,
    parse,
    respond,
)
from reckon_sales_agent.conversations import (
    assignment,
    attributes,
    hours,
    labels,
    macros,
    permissions,
    retention,
    rules,
    sla,
    teams,
    views,
)
from reckon_sales_agent.conversations import canned as canned_mod


def _read(c, fn):
    def run():
        permissions.assert_can(c, "view")
        return fn(c)

    return respond(run)


def _save(c, fn, id_: Any, data: Any):
    return respond(lambda: {"id": fn(c.company, c.user, parse(data, {}) or {},
                                     str(id_).strip() or None if id_ else None)})


def _delete(c, fn, id_: str, what: str):
    def run():
        fn(c.company, c.user, name_arg(id_, what))
        return {"done": True}

    return respond(run)


# labels
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_labels():
    return _read(_company(), lambda c: {"items": labels.list_labels(c.company)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_label(data: Any = None, id: str | None = None):
    return _save(_company(), labels.save_label, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def delete_label(id: str):
    return _delete(_company(), labels.delete_label, id, "label")


# teams
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_teams():
    return _read(_company(), lambda c: {"items": teams.list_teams(c.company)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_team(data: Any = None, id: str | None = None):
    return _save(_company(), teams.save_team, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def delete_team(id: str):
    return _delete(_company(), teams.delete_team, id, "team")


# quick replies
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_canned_responses(search: str = ""):
    return _read(_company(), lambda c: {"items": canned_mod.search_canned(c.company, c, str(search or "")[:60], None)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def save_canned_response(data: Any = None, id: str | None = None):
    return _save(_company(), canned_mod.save_canned, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def delete_canned_response(id: str):
    return _delete(_company(), canned_mod.delete_canned, id, "quick reply")


# macros
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_macros():
    return _read(_company(), lambda c: {"items": macros.list_macros(c.company, c.user)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def save_macro(data: Any = None, id: str | None = None):
    return _save(_company(), macros.save_macro, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def delete_macro(id: str):
    return _delete(_company(), macros.delete_macro, id, "macro")


# rules
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("manage_config")
def list_rules():
    def run(c):
        permissions.assert_can(c, "manage_config")
        return {"items": rules.list_rules(c.company), "actions": list(rules.ACTIONS), "events": list(rules.EVENTS),
                "fields": list(rules.FIELDS), "operators": list(rules.OPERATORS)}

    return _read(_company(), run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_rule(data: Any = None, id: str | None = None):
    return _save(_company(), rules.save_rule, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def delete_rule(id: str):
    return _delete(_company(), rules.delete_rule, id, "rule")


# business hours
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("manage_config")
def list_business_hours():
    return _read(_company(), lambda c: {"items": hours.list_hours(c.company)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_business_hours(data: Any = None, id: str | None = None):
    return _save(_company(), hours.save_hours, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def delete_business_hours(id: str):
    return _delete(_company(), hours.delete_hours, id, "schedule")


# SLA
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("manage_config")
def list_sla_policies():
    return _read(_company(), lambda c: {"items": sla.list_policies(c.company)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_sla_policy(data: Any = None, id: str | None = None):
    return _save(_company(), sla.save_policy, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def delete_sla_policy(id: str):
    return _delete(_company(), sla.delete_policy, id, "policy")


# attributes
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_attributes(applies_to: str | None = None):
    return _read(_company(), lambda c: {"items": attributes.list_definitions(c.company, applies_to or None)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_attribute(data: Any = None, id: str | None = None):
    return _save(_company(), attributes.save_definition, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def delete_attribute(id: str):
    return _delete(_company(), attributes.delete_definition, id, "attribute")


# saved views (folders): a person's own are not manager-only
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_saved_views():
    return _read(_company(), lambda c: {"items": views.list_views(c.company, c.user)})


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def save_saved_view(data: Any = None, id: str | None = None):
    return _save(_company(), views.save_view, id, data)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def delete_saved_view(id: str):
    return _delete(_company(), views.delete_view, id, "folder")


# availability
@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def set_my_status(status: str):
    def run():
        c = _company()
        permissions.assert_can(c, "reply")
        assignment.set_my_status(c.company, c.user, status)
        return {"status": status}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_agents():
    def run(c):
        users = frappe.get_all("Tenant User Assignment", filters={"company": c.company, "active": 1}, pluck="user", limit=500)
        names = {r.name: r.full_name for r in frappe.get_all("User", filters={"name": ["in", users or [""]], "enabled": 1},
                                                              fields=["name", "full_name"], limit=500)}
        states = {r.user: r.status for r in frappe.get_all("Conv Agent Status", filters={"company": c.company},
                                                           fields=["user", "status"], limit=500)}
        return {"items": [{"user": u, "name": names[u] or u, "status": states.get(u, "Offline")}
                          for u in sorted(users) if u in names]}

    return _read(_company(), run)


# notification switches (own)
@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def get_notification_prefs():
    def run(c):
        row = frappe.db.get_value("Conv Notification Pref", {"company": c.company, "user": c.user},
                                  ["on_assigned", "on_mention", "on_new_in_my_inbox", "on_sla_risk", "email_digest"],
                                  as_dict=True)
        return dict(row) if row else {"on_assigned": 1, "on_mention": 1, "on_new_in_my_inbox": 1, "on_sla_risk": 1,
                                      "email_digest": 0}

    return _read(_company(), run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def save_notification_prefs(data: Any = None):
    def run():
        c = _company()
        permissions.assert_can(c, "view")
        values = {k: 1 if (parse(data, {}) or {}).get(k) else 0 for k in
                  ("on_assigned", "on_mention", "on_new_in_my_inbox", "on_sla_risk", "email_digest")}
        from reckon_sales_agent.conversations import service

        service._company_lock(c.company)
        name = frappe.db.get_value("Conv Notification Pref", {"company": c.company, "user": c.user})
        if name:
            frappe.db.set_value("Conv Notification Pref", name, values)
        else:
            frappe.get_doc({"doctype": "Conv Notification Pref", "company": c.company, "user": c.user, **values}).insert(
                ignore_permissions=True)
        return values

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("manage_config")
def get_privacy_settings():
    """How long conversations are kept, and what the next daily clean-up would hide and remove (counts only)."""
    def run():
        c = _company()
        permissions.assert_can(c, "manage_config")
        return {"retention_months": retention.get_months(c.company), "preview": retention.preview_expired(c.company)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("manage_config")
def save_privacy_settings(retention_months: Any = None):
    def run():
        c = _company()
        months = retention.set_months(c.company, c.user, retention_months)
        return {"retention_months": months, "preview": retention.preview_expired(c.company)}

    return respond(run)
