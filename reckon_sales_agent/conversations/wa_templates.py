"""Approved WhatsApp templates in the inbox (WA2). Owner: CA1.

Free text on WhatsApp works for 24 hours after the customer last wrote; after that only an approved template may be sent.
``list_templates`` shows the Company's approved templates for the inbox's WhatsApp number and whether the window is open;
``send_template`` queues one with its filled-in values through the same delivery path as any reply.
"""

from __future__ import annotations

import json

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import i18n, wa_connection
from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.i18n import Msg
from reckon_sales_agent.conversations.wa_numbers import extra_account
from reckon_sales_agent.providers.whatsapp_templates import (
    TemplateSource,
    WhatsAppTemplate,
    clean_param,
)

NOT_WHATSAPP = "This conversation is not on WhatsApp."
NO_ACCOUNT = "Connect your WhatsApp number first (Conversation settings, WhatsApp)."


def _context(company: str, conversation: str):
    """(conversation row, inbox row, WhatsApp account) of a WhatsApp conversation of this Company."""
    import frappe

    from reckon_sales_agent.conversations import messages, service

    conv = messages._conv(company, conversation)
    inbox = messages._inbox(company, conv.inbox)
    if inbox.channel_type != "WhatsApp":
        raise ValidationFailed(NOT_WHATSAPP)
    account = frappe.db.get_value("Conv Inbox", inbox.name, "whatsapp_account")
    # One Company per WhatsApp account: an account that belongs to another Company is never used.
    owner = frappe.db.get_value("Sales Agent Settings", {"whatsapp_account": account}, "name") if account else None
    if not account or (owner != company and not (owner is None and extra_account(company, account))):
        raise ValidationFailed(NO_ACCOUNT)
    return conv, inbox, account, service


def list_templates(company: str, conversation: str, actor: str, source: TemplateSource | None = None) -> dict:
    from reckon_sales_agent.conversations import messages, service

    service.authorize(company, actor, "view", conversation)
    conv, inbox, account, _service = _context(company, conversation)
    window = messages._window(company, conv, inbox, service.utcnow())
    extra = extra_account(company, account)
    info = wa_connection.connection_info(company, extra)
    try:
        approved = (source or wa_connection.CompanyTemplates(company)).approved(account)
    except ChannelError as exc:  # the connection needs to be made again, or Meta said no: the thread explains it
        if not info["reconnect"]:
            raise ValidationFailed(exc.message_for_user) from None
        approved = []
        info = wa_connection.connection_info(company, extra)
    items = [{"name": t.name, "language": t.language, "category": t.category, "body": t.body, "params": t.params,
              "preview": t.preview()} for t in approved]
    return {"items": items, "window_open": bool(window.open), "reason": i18n.shown(window.reason), "connection": info}


def refresh_templates(company: str, conversation: str, actor: str, source: TemplateSource | None = None) -> dict:
    """"Refresh" in the template picker: read this Company's approved templates from Meta again."""
    from reckon_sales_agent.conversations import service

    service.authorize(company, actor, "reply", conversation)
    _conv, _inbox, account, _service = _context(company, conversation)
    if source is None:
        extra = extra_account(company, account)
        try:
            wa_connection.forget_templates(company)
            if wa_connection.route_for(company, extra).kind == wa_connection.OWN:
                wa_connection.refresh_templates(company, account=extra)
        except ChannelError as exc:
            if not wa_connection.connection_info(company, extra)["reconnect"]:
                raise ValidationFailed(exc.message_for_user) from None
    return list_templates(company, conversation, actor, source)


def send_template(company: str, conversation: str, actor: str, template: str, params, source: TemplateSource | None = None):
    """Queue an approved template. Raises a plain ``ValidationFailed`` for anything that cannot be sent."""
    import frappe

    from reckon_sales_agent.conversations import messages, service

    service.authorize(company, actor, "reply", conversation)
    conv, inbox, account, _service = _context(company, conversation)
    if not inbox.enabled:
        raise ValidationFailed("This inbox is turned off.")
    reason = messages._blocked_reason(company, conv.prospect)
    if reason:
        raise ValidationFailed(reason)
    if not frappe.get_meta("Sales Chat Message").has_field("template_json"):
        raise ValidationFailed("Template messages will work after the next update.")
    try:
        approved = (source or wa_connection.CompanyTemplates(company)).approved(account)
    except ChannelError as exc:
        raise ValidationFailed(exc.message_for_user) from None
    chosen: WhatsAppTemplate | None = next((t for t in approved if t.name == str(template or "")), None)
    if not chosen:
        raise ValidationFailed("This template is not approved for your WhatsApp number. Choose another one.")
    if isinstance(params, str):
        try:
            params = json.loads(params or "[]")
        except ValueError:
            raise ValidationFailed("The template values do not look right.") from None
    values = tuple(clean_param(v) for v in (params or []))
    if len(values) != chosen.params or not all(values):
        raise ValidationFailed(Msg("This template needs {0} value(s); fill in every one.", chosen.params) if chosen.params
                               else "This template has no values to fill in.")
    return messages.queue_template(company, conv, inbox, actor, chosen.preview(values),
                                   {"name": chosen.name, "language": chosen.language, "params": list(values)})
