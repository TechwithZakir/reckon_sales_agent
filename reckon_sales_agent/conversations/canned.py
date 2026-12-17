"""Canned responses: whitelisted variable rendering, search and the Company's list. Owner: CA1."""

from __future__ import annotations

import re

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import service
from reckon_sales_agent.conversations.i18n import Msg
from reckon_sales_agent.conversations.types import UserCtx

VARIABLES = ("contact.name", "agent.name", "conversation.id")  # the only names a template may use (no Jinja)
_VAR = re.compile(r"\{\{\s*([a-z_.]+)\s*\}\}")
_CODE = re.compile(r"^[a-z0-9_-]{1,32}$")
FIELDS = ["name", "short_code", "title", "body_text", "language", "scope", "owner_user", "inbox"]


def render_template(text: str, variables: dict[str, str]) -> str:
    """Replace whitelisted ``{{name}}`` placeholders; any other placeholder becomes empty, so nothing else is evaluated."""
    def swap(match: re.Match) -> str:
        key = match.group(1)
        return str(variables.get(key, "")).replace("{{", "").replace("}}", "") if key in VARIABLES else ""

    return _VAR.sub(swap, text or "")


def search_canned(company: str, ctx: UserCtx, query: str, inbox: str | None) -> list[dict]:
    import frappe

    rows = frappe.get_all("Conv Canned Response", filters={"company": company}, fields=FIELDS, order_by="short_code asc",
                          limit=500)
    needle = (query or "").strip().casefold().lstrip("/")
    out = []
    for r in rows:
        if r.scope == "Personal" and r.owner_user != ctx.user:
            continue
        if inbox and r.inbox and r.inbox != inbox:
            continue
        if needle and needle not in f"{r.short_code} {r.title} {r.body_text}".casefold():
            continue
        out.append(dict(r))
        if len(out) >= 20:
            break
    return out


def save_canned(company: str, actor: str, data: dict, name: str | None = None) -> str:
    code = str(data.get("short_code") or "").strip().lower()
    scope = data.get("scope") or "Company"
    body = str(data.get("body_text") or "").strip()
    if not _CODE.match(code):
        raise ValidationFailed("The short code can use lowercase letters, numbers, - and _ (up to 32).")
    if scope not in ("Company", "Personal"):
        raise ValidationFailed("Choose Company or Personal.")
    if not body or len(body) > 3000:
        raise ValidationFailed("Write the reply (up to 3000 characters).")
    for found in _VAR.findall(body):
        if found not in VARIABLES:
            raise ValidationFailed(Msg("Only these placeholders can be used: {0}", ", ".join("{{" + v + "}}" for v in VARIABLES)))
    action = "reply" if scope == "Personal" else "manage_config"  # an agent keeps personal ones, managers the shared ones
    service.authorize(company, actor, action)
    if name:
        existing = service.own(company, "Conv Canned Response", name, ["scope", "owner_user"])
        if existing.scope == "Personal" and existing.owner_user != actor:
            raise service.PermissionDenied("You do not have permission to do this.")
    if data.get("inbox"):
        service.own(company, "Conv Inbox", data["inbox"])
    service._company_lock(company)
    import frappe

    clash = frappe.get_all("Conv Canned Response", filters={"company": company, "short_code": code}, fields=["name", "scope", "owner_user"])
    for row in clash:
        if row.name != name and (scope == "Company" or row.scope == "Company" or row.owner_user == actor):
            raise ValidationFailed("That short code is already used.")
    values = {"short_code": code, "title": " ".join(str(data.get("title") or code).split())[:80], "body_text": body,
              "language": str(data.get("language") or "")[:10] or None, "scope": scope,
              "owner_user": actor if scope == "Personal" else None, "inbox": data.get("inbox") or None}
    return service.config_save(company, actor, "Conv Canned Response", values, tuple(values), name, action=action)


def delete_canned(company: str, actor: str, name: str) -> None:
    row = service.own(company, "Conv Canned Response", name, ["scope", "owner_user"])
    if row.scope == "Personal" and row.owner_user == actor:
        service.config_delete(company, actor, "Conv Canned Response", name, action="reply")
        return
    service.config_delete(company, actor, "Conv Canned Response", name)
