"""Sending and templates with the Company's OWN WhatsApp connection (ES3). Owner: CA1.

A Company that connected its number through Meta Embedded Signup (``Sales WhatsApp Connection``, written by CA3) sends with
its own token and phone number id and reads its own approved templates from its own WABA. A Company without such a
connection keeps the shared path (the provider app's account) exactly as before. Rules:

* the Company is the one the conversation belongs to, never anything from a request; a connection of another Company is
  never read (``connection_for_account`` must name the same Company);
* a Company that has its own connection which is not Connected (token expired, disconnected) never falls back to the shared
  account: the send fails with "Reconnect WhatsApp";
* Meta answering 190, 0 or 401 marks the connection "Token expired" once and is never retried;
* the token is never logged, returned or stored by this module.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.providers.whatsapp_signup import SignupError
from reckon_sales_agent.providers.whatsapp_templates import (
    FrappeWhatsAppTemplates,
    WhatsAppTemplate,
)

DOCTYPE = "Sales WhatsApp Connection"
TEMPLATE_CACHE = "rsa_wa_tpl:"
TEMPLATE_SECONDS = 3600
RECONNECT = "WhatsApp needs to be connected again. Use Reconnect WhatsApp."
SHARED, OWN, EXPIRED, DISCONNECTED = "Shared", "Connected", "Token expired", "Disconnected"


@dataclass(frozen=True)
class Route:
    kind: str                                  # Shared, Connected, Token expired, Disconnected
    company: str
    phone_number_id: str = ""
    waba_id: str = ""
    token: str = field(default="", repr=False)  # never shown


def _row(company: str, account: str | None = None) -> dict | None:
    """The connection behind ``account`` (the main number when None). None means the account was given by the system
    provider and uses the shared path."""
    import frappe

    if not frappe.db.table_exists(DOCTYPE):  # before the migrate that adds it, every Company is on the shared path
        return None
    rows = frappe.get_all(DOCTYPE, filters={"company": company}, limit=20, order_by="modified desc",
                          fields=["name", "status", "phone_number_id", "waba_id", "whatsapp_account"])
    wanted = account or frappe.db.get_value("Sales Agent Settings", company, "whatsapp_account")
    if not wanted:  # nothing chosen: a disconnected or expired connection still decides
        live = [r for r in rows if r.status == "Connected"]
        return (live or rows or [None])[0]
    match = next((r for r in rows if r.whatsapp_account == wanted), None)
    if not match and rows:  # the same number under another name is still this Company's connection
        phone = frappe.db.get_value("WhatsApp Account", wanted, "phone_id")
        match = next((r for r in rows if phone and r.phone_number_id == phone), None)
    return match


def route_for(company: str, account: str | None = None) -> Route:
    from reckon_sales_agent.agents import whatsapp_signup

    row = _row(company, account)
    if not row:
        return Route(SHARED, company)
    if row.status != "Connected":
        return Route(EXPIRED if row.status == EXPIRED else DISCONNECTED, company)
    conn = whatsapp_signup.connection_for_account(row.whatsapp_account)
    if not conn or conn.company != company or not conn.token:
        return Route(EXPIRED, company)  # a missing token is the same as an expired one: connect again
    return Route(OWN, company, conn.phone_number_id, conn.waba_id, conn.token)


def mark_expired(company: str, account: str | None = None) -> None:
    """Token expired: through CA3's state function when it has one, else the row's own fields. Idempotent."""
    import frappe

    from reckon_sales_agent.agents import whatsapp_signup

    # Name the number: with several, "the current one" could be a different number that still works.
    account = account or frappe.db.get_value("Sales Agent Settings", company, "whatsapp_account")
    function = getattr(whatsapp_signup, "mark_token_expired", None)
    if function:
        function(company, account=account) if account else function(company)
        return
    row = _row(company, account)
    if row and row.status == "Connected":
        frappe.db.set_value(DOCTYPE, row.name, {"status": EXPIRED, "last_error": "token"})
        from reckon_sales_agent.conversations import service

        service.audit(company, None, "whatsapp_token_expired", "system", "System", {})


def _client(client=None):
    import frappe

    from reckon_sales_agent.providers.whatsapp_cloud import WhatsAppCloud

    return client or WhatsAppCloud(version=frappe.conf.get("whatsapp_graph_version"))


def _reason(exc: SignupError) -> str:
    from reckon_sales_agent.conversations import wa_status

    code = str(exc.code or "")
    return wa_status.CODE_REASONS.get(code) or str(exc)


def send(company: str, recipient: str, text: str, template: str | None, params: tuple[str, ...] = (),
         language: str = "en", client=None, account: str | None = None) -> str | None:
    """Send with the Company's own connection. Returns Meta's message id. Raises ``ChannelError`` with a plain reason.
    Only call this when ``route_for(company).kind`` is Connected."""
    route = route_for(company, account)
    if route.kind != OWN:
        raise ChannelError(RECONNECT)
    cloud = _client(client)
    try:
        if template:
            result = cloud.send_template(route.token, route.phone_number_id, recipient, template, language, tuple(params))
        else:
            result = cloud.send_text(route.token, route.phone_number_id, recipient, text)
    except SignupError as exc:
        if exc.kind == "token":
            mark_expired(company, account)
            raise ChannelError(RECONNECT) from None  # never retried: the person reconnects first
        raise ChannelError(_reason(exc)) from None
    return result.message_id


# --------------------------------------------------------------------------- templates, per Company


def _key(company: str, account: str | None) -> str:
    return TEMPLATE_CACHE + company + (f"|{account}" if account else "")


def _cache_get(company: str, account: str | None = None) -> list[WhatsAppTemplate] | None:
    import frappe

    raw = frappe.cache.get_value(_key(company, account))
    if not raw:
        return None
    try:
        return [WhatsAppTemplate(str(r["name"]), str(r["language"]), str(r["category"]), str(r["body"]), int(r["params"]))
                for r in json.loads(raw if isinstance(raw, str) else raw.decode("utf-8"))]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _cache_put(company: str, items: list[WhatsAppTemplate], account: str | None = None) -> None:
    import frappe

    frappe.cache.set_value(_key(company, account), json.dumps([
        {"name": t.name, "language": t.language, "category": t.category, "body": t.body, "params": t.params}
        for t in items]), expires_in_sec=TEMPLATE_SECONDS)


def forget_templates(company: str) -> None:
    """Drop the Company's cached templates: the next look reads them again from Meta."""
    import frappe

    from reckon_sales_agent.conversations.wa_numbers import own_accounts

    for account in (None, *own_accounts(company)):
        frappe.cache.set_value(_key(company, account), "", expires_in_sec=1)


def refresh_templates(company: str, client=None, account: str | None = None) -> list[WhatsAppTemplate]:
    """Read this Company's approved templates from ITS OWN WABA and keep them for an hour."""
    route = route_for(company, account)
    if route.kind != OWN:
        raise ChannelError(RECONNECT)
    try:
        items = _client(client).approved_templates(route.token, route.waba_id)
    except SignupError as exc:
        if exc.kind == "token":
            mark_expired(company, account)
            raise ChannelError(RECONNECT) from None
        raise ChannelError(_reason(exc)) from None
    _cache_put(company, items, account)
    return items


class CompanyTemplates:
    """A ``TemplateSource`` bound to one Company: its own WABA when it has a connection, else the shared provider account."""

    def __init__(self, company: str, client=None):
        self.company, self._client = company, client

    def approved(self, whatsapp_account: str) -> list[WhatsAppTemplate]:
        from reckon_sales_agent.conversations.wa_numbers import extra_account

        extra = extra_account(self.company, whatsapp_account)
        route = route_for(self.company, extra)
        if route.kind == SHARED:
            return FrappeWhatsAppTemplates().approved(whatsapp_account)
        if route.kind != OWN:
            raise ChannelError(RECONNECT)
        return _cache_get(self.company, extra) or refresh_templates(self.company, self._client, extra)


# --------------------------------------------------------------------------- what the thread shows


def connection_info(company: str, account: str | None = None) -> dict:
    """For the thread: the state of this Company's WhatsApp connection and whether to show "Reconnect WhatsApp"."""
    kind = route_for(company, account).kind
    return {"state": kind, "reconnect": kind in (EXPIRED, DISCONNECTED), "own": kind != SHARED}


# --------------------------------------------------------------------------- template events from Meta


def on_template_event(payload) -> int:
    """``message_template_status_update`` and its relatives name the WABA in ``entry[].id`` (no phone number). The
    Company that owns that WABA forgets its cached templates, so the next look reads the new status from Meta. A WABA that
    no Company holds is dropped and logged without the body. Returns how many Companies were refreshed."""
    import frappe

    from reckon_sales_agent.conversations import wa_routing

    done = set()
    entries = payload.get("entry") if isinstance(payload, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        changes = entry.get("changes") if isinstance(entry, dict) else None
        fields = {c.get("field") for c in changes if isinstance(c, dict)} if isinstance(changes, list) else set()
        if not fields & TEMPLATE_FIELDS:
            continue
        waba = wa_routing._id(entry.get("id"))
        rows = frappe.get_all(DOCTYPE, filters={"waba_id": waba}, pluck="company", limit=3) if waba else []
        if len(set(rows)) != 1:
            wa_routing._drop("unknown_waba", waba)
            continue
        forget_templates(rows[0])
        done.add(rows[0])
    return len(done)


TEMPLATE_FIELDS = frozenset({"message_template_status_update", "message_template_quality_update",
                             "message_template_components_update", "template_category_update"})
