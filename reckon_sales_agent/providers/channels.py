"""Outreach channel adapters: Email, SMS, WhatsApp, chat replies (Messenger, Instagram, website chat), and CRM
tasks for human steps.

The campaign engine decides *whether* to send (approval, suppression,
limits); a channel only knows *how*. Each channel also decides whether a
member can be reached on it, so consent rules live in one place:
SMS and WhatsApp require recorded consent; a public phone number is never
treated as permission.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

import frappe
from frappe.utils import add_days, nowdate

from reckon_sales_agent.constants import CHAT_CHANNELS, TASK_CHANNELS
from reckon_sales_agent.discovery.normalize import normalize_phone

SMS_MAX_CHARS = 459  # three concatenated GSM segments


@dataclass
class SendResult:
    provider_message_id: str | None = None
    detail: str | None = None


class ChannelUnavailable(Exception):
    pass


def html_to_text(value: str) -> str:
    text = re.sub(r"<br\s*/?>|</p>", "\n", value or "", flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(text)).strip()


def reachability(channel: str, prospect, settings) -> tuple[bool, str, str | None]:
    """(reachable, reason, recipient) for one channel."""
    if channel == "Email":
        if not prospect.email:
            return False, "No email.", None
        if prospect.get("email_status") == "Invalid":
            return False, f"The email address failed the check ({prospect.get('email_check_note') or 'invalid'}).", None
        if prospect.get("optin_status") == "Unconfirmed":
            return False, "The email address is not confirmed yet.", None  # double opt-in: nothing until they confirm
        return True, "Public business email.", prospect.email
    if channel in ("SMS", "WhatsApp"):
        phone = normalize_phone(prospect.phone)
        if not phone:
            return False, "No phone number.", None
        if channel == "SMS":
            if not settings.sms_enabled:
                return False, "SMS is off in settings.", None
            if not prospect.sms_consent:
                return False, "No recorded SMS consent.", None
        else:
            if not settings.whatsapp_enabled:
                return False, "WhatsApp is off in settings.", None
            if not prospect.whatsapp_consent:
                return False, "No recorded WhatsApp opt-in.", None
        return True, f"{channel} consent recorded.", phone
    if channel in CHAT_CHANNELS:
        from reckon_sales_agent.agents.chat import reachable

        return reachable(channel, prospect.name)
    if channel == "Call Task":
        # Live test: approved phone-only leads from Brave Places cannot enter the CRM until their name is confirmed
        # (source retention), so a call goes to a ToDo on the prospect; the call itself confirms the business.
        if not normalize_phone(prospect.phone):
            return False, "No phone number to call.", None
        return True, "Call task for a salesperson.", prospect.crm_lead or prospect.name
    if channel in TASK_CHANNELS:
        if not prospect.crm_lead:
            return False, "Not in the CRM yet.", None
        return True, "CRM task for the lead owner.", prospect.crm_lead
    return False, f"Unknown channel {channel}.", None


def send(channel: str, message, settings) -> SendResult:
    if channel == "Email":
        return _email(message, settings)
    if channel == "SMS":
        from reckon_sales_agent.providers.sms import send as send_sms

        return SendResult(send_sms(message, settings))
    if channel == "WhatsApp":
        return _whatsapp(message, settings)
    if channel in CHAT_CHANNELS:
        from reckon_sales_agent.agents.chat import deliver

        return SendResult(provider_message_id=deliver(message))
    if channel in TASK_CHANNELS:
        return create_task(message.prospect, f"{channel.replace(' Task', '')}: {message.subject}",
                           html_to_text(message.body), settings)
    raise ChannelUnavailable(channel)


def _email(message, settings) -> SendResult:
    if settings.get("email_provider") == "Twilio SendGrid":
        from reckon_sales_agent.providers.twilio import send_email

        return SendResult(send_email(message, settings))
    if settings.get("email_provider") == "Brevo":
        from reckon_sales_agent.providers.brevo import send_email as send_brevo

        return SendResult(send_brevo(message, settings))
    from frappe.core.doctype.communication.email import make

    account = None  # the chosen account's address, when it is set up for outgoing mail; else the default
    if settings.get("email_account"):
        account = frappe.db.get_value("Email Account", {"name": settings.get("email_account"), "enable_outgoing": 1}, "email_id")
    account = account or frappe.db.get_value("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}, "email_id")
    result = make(
        doctype="Sales Outreach Message",
        name=message.name,
        content=message.body,
        subject=message.subject,
        recipients=message.recipient,
        sender=account,
        sender_full_name=settings.sender_name or message.company,
        send_email=True,
        communication_medium="Email",
    )
    return SendResult(frappe.db.get_value("Communication", result.get("name"), "message_id"))


def _whatsapp(message, settings) -> SendResult:
    if settings.get("whatsapp_provider") == "WhatChimp":
        from reckon_sales_agent.providers.whatchimp import send_text

        return SendResult(provider_message_id=send_text(message, settings))
    if "frappe_whatsapp" not in frappe.get_installed_apps():
        raise ChannelUnavailable("Install the frappe_whatsapp app to send WhatsApp messages.")
    from reckon_sales_agent.usage import get_settings

    account = get_settings(message.company).get("whatsapp_account")
    if not account:  # no account on the record would send from the provider app's default number: never another Company's
        raise ChannelUnavailable("Connect your WhatsApp number first.")
    if frappe.db.table_exists("Sales WhatsApp Connection") and frappe.db.get_value(
            "Sales WhatsApp Connection", {"company": message.company, "whatsapp_account": account,
                                          "status": ["!=", "Connected"]}, "name"):
        raise ChannelUnavailable("Your WhatsApp is not connected. Connect it again first.")  # expired or disconnected
    values = {
        "doctype": "WhatsApp Message",
        "type": "Outgoing",
        "to": message.recipient.lstrip("+"),
        "message": html_to_text(message.body)[:4000],
        "content_type": "text",
    }
    # Only a real outreach message is referenced. A conversation reply has none, and a link to a record that does not
    # exist makes Frappe refuse the whole message before WhatsApp is ever called.
    if message.name and frappe.db.exists("Sales Outreach Message", message.name):
        values.update({"reference_doctype": "Sales Outreach Message", "reference_name": message.name})
    if message.get("whatsapp_template"):
        # Outside the 24-hour window only an approved template may be sent.
        meta = frappe.get_meta("WhatsApp Message")
        if not (meta.has_field("message_type") and meta.has_field("template")):
            raise ChannelUnavailable("This frappe_whatsapp version cannot send templates.")
        values.update({"message_type": "Template", "template": message.whatsapp_template})
        if meta.has_field("body_param") and message.get("whatsapp_params"):
            values["body_param"] = message.whatsapp_params
    values["whatsapp_account"] = account  # the Company's own WhatsApp account, never another tenant's
    doc = frappe.get_doc(values)
    # Marks our own send for the receipt hook that runs inside insert(): unmarked, a conversation reply (which has no
    # reference record) is filed a second time as "sent outside the inbox" and saving its status then clashes.
    if getattr(doc, "flags", None) is not None:  # every Frappe document has flags
        doc.flags.rsa_own_send = True
    doc.insert(ignore_permissions=True)
    return SendResult(doc.get("message_id") or doc.name)


def meta_send(company: str, social_account: str | None, channel: str, recipient: str, text: str) -> str:
    """One Messenger or Instagram text reply through the Graph Send API (Conversations adapter). Returns the message id.

    The account must belong to ``company`` and be the one the customer wrote to; the token is read here and never
    returned or logged. Raises ``ChannelUnavailable`` with a plain reason.
    """
    import requests

    from reckon_sales_agent.agents.chat import ACCOUNT_PLATFORM, MAX_TEXT, send_params
    from reckon_sales_agent.providers.llm import http_reason

    platform = ACCOUNT_PLATFORM.get(channel)
    if not platform or not social_account:
        raise ChannelUnavailable(f"Connect your {channel} account first.")
    row = frappe.db.get_value("Sales Social Account", social_account, ["company", "enabled", "platform"], as_dict=True)
    if not row or row.company != company or not row.enabled or row.platform != platform:
        raise ChannelUnavailable(f"The {channel} account is no longer connected.")
    account = frappe.get_doc("Sales Social Account", social_account)
    token = account.get_password("access_token", raise_exception=False)
    page_id = account.get("linked_page_id") or account.account_id if channel == "Instagram" else account.account_id
    try:
        response = requests.post(f"https://graph.facebook.com/v23.0/{page_id}/messages",
                                 json=send_params(recipient, text[:MAX_TEXT]), params={"access_token": token}, timeout=30)
    except requests.RequestException as exc:
        raise ChannelUnavailable(f"{channel} could not be reached.") from exc
    if response.status_code >= 400:
        raise ChannelUnavailable(f"{channel} refused the reply: {http_reason(response)}")
    return str((response.json() or {}).get("message_id") or "")


def create_task(prospect_name: str, title: str, description: str, settings, priority: str = "Medium") -> SendResult:
    """A CRM Task on the prospect's lead, assigned to the lead owner.

    A follow-up is never dropped: an approved prospect is synced to the CRM first, and one the CRM
    cannot take yet (its name is still held under the source's terms) gets a ToDo instead.
    """
    # Live test: the first call tasks lacked the number to call; every task now starts with how to reach the lead.
    description = "\n".join(filter(None, [_contact_line(prospect_name), description]))
    lead = frappe.db.get_value("Sales Prospect", prospect_name, "crm_lead") or _sync_approved(prospect_name)
    if not lead:
        return _todo(prospect_name, title, description, settings, priority)
    # Live test: a lead without an owner left the task unassigned; the lead's owner takes it (CRM owner first).
    owner = _assignee(prospect_name, settings)
    task = frappe.get_doc({
        "doctype": "CRM Task",
        "title": title[:140],
        "description": html.escape(description or "").replace("\n", "<br>"),
        "status": "Todo",
        "priority": priority,
        "due_date": add_days(nowdate(), int(settings.task_due_days or 1)),
        "assigned_to": owner,
        "reference_doctype": "CRM Lead",
        "reference_docname": lead,
    }).insert(ignore_permissions=True)
    return SendResult(task.name, "task")


def _sync_approved(prospect_name: str) -> str | None:
    from reckon_sales_agent.crm_sync import sync_to_crm

    prospect = frappe.get_doc("Sales Prospect", prospect_name)
    if prospect.review_status != "Approved":
        return None
    from reckon_sales_agent.autopilot import waits_for_person
    from reckon_sales_agent.usage import get_settings

    if waits_for_person(prospect.as_dict(), get_settings(prospect.company).as_dict()):
        return None
    try:
        return sync_to_crm(prospect)
    except frappe.ValidationError:
        return None


def _finder(prospect_name: str) -> str:
    owner = frappe.db.get_value("Sales Prospect", prospect_name, "owner")
    return owner if owner and owner != "Guest" else "Administrator"


def _assignee(prospect_name: str, settings) -> str:
    """The lead's owner (one person across its calls, follow-ups and chats; see agents/ownership.py)."""
    from reckon_sales_agent.agents.ownership import owner_for

    return owner_for(prospect_name, settings) or _finder(prospect_name)


def _contact_line(prospect_name: str) -> str:
    row = frappe.db.get_value("Sales Prospect", prospect_name, ["business_name", "phone", "email", "city", "address"],
                              as_dict=True) or {}
    parts = [f"Phone: {row.get('phone')}" if row.get("phone") else "", f"Email: {row.get('email')}" if row.get("email")
             else "", row.get("address") or row.get("city") or ""]
    return f"{row.get('business_name') or ''} · " + " · ".join(p for p in parts if p) if any(parts) else ""


def _todo(prospect_name: str, title: str, description: str, settings, priority: str) -> SendResult:
    """A ToDo on the prospect for whoever found it, when there is no CRM lead to hang a task on."""
    company = frappe.db.get_value("Sales Prospect", prospect_name, "company")
    todo = frappe.get_doc({
        "doctype": "ToDo",
        "description": f"<b>{html.escape(title[:140])}</b><br>" + html.escape(description or "").replace("\n", "<br>"),
        "status": "Open",
        "priority": priority if priority in ("Low", "Medium", "High") else "Medium",
        "date": add_days(nowdate(), int(settings.task_due_days or 1)),
        "allocated_to": _assignee(prospect_name, settings),
        "reference_type": "Sales Prospect",
        "reference_name": prospect_name,
        "rsa_company": company,
    }).insert(ignore_permissions=True)
    return SendResult(todo.name, "todo")
