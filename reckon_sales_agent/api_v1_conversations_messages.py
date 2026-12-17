"""Conversations API, messages (CA1): replies, notes, drafts, delivery retries, macros, quick replies."""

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
from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations import (
    canned,
    i18n,
    messages,
    permissions,
    rules,
    wa_templates,
)


def _outcome(o) -> dict:
    return {"message": o.message, "status": o.status, "reason": i18n.shown(o.reason)}


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def send_reply(id: str, text: str, attachments: Any = None, reply_to: str | None = None):
    def run():
        c = _company()
        conv = name_arg(id)
        files = messages.verified_attachments(c.company, conv, c.user, parse(attachments, []) or [])
        return _outcome(messages.send_reply(c.company, conv, c.user, text, files, reply_to or None))

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_whatsapp_templates(id: str):
    """The approved WhatsApp templates for this conversation's number, and whether free text is still allowed."""
    def run():
        c = _company()
        return wa_templates.list_templates(c.company, name_arg(id), c.user)

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
@_require_role("reply")
def refresh_whatsapp_templates(id: str):
    """Read this Company's approved templates from Meta again (the "Refresh" link in the template picker)."""
    def run():
        c = _company()
        return wa_templates.refresh_templates(c.company, name_arg(id), c.user)

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def send_whatsapp_template(id: str, template: str, params: Any = None):
    """Send an approved WhatsApp template; ``params`` is a JSON list with one text for each {{n}} in the template."""
    def run():
        c = _company()
        return _outcome(wa_templates.send_template(c.company, name_arg(id), c.user, str(template or "")[:200], parse(params, []) or []))

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("note")
def add_note(id: str, text: str, mentions: Any = None):
    def run():
        c = _company()
        users = tuple(str(m) for m in (parse(mentions, []) or [])[:20])
        return {"message": messages.add_note(c.company, name_arg(id), c.user, text, users)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def approve_draft(message: str):
    return respond(lambda: _outcome(messages.approve_draft(_company().company, name_arg(message, "message"), _company().user)))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def edit_draft(message: str, text: str):
    return respond(lambda: _outcome(messages.edit_draft(_company().company, name_arg(message, "message"), _company().user, text)))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def discard_draft(message: str):
    def run():
        c = _company()
        messages.discard_draft(c.company, name_arg(message, "message"), c.user)
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def retry_delivery(message: str):
    return respond(lambda: _outcome(messages.retry_delivery(_company().company, name_arg(message, "message"), _company().user)))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("view")
def run_macro(id: str, macro: str):
    def run():
        c = _company()
        rules.run_macro(c.company, name_arg(id), name_arg(macro, "macro"), c.user)
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def list_canned(search: str = "", inbox: str | None = None):
    def run():
        c = _company()
        from reckon_sales_agent.conversations import permissions

        permissions.assert_can(c, "reply")
        return {"items": canned.search_canned(c.company, c, str(search or "")[:60], inbox or None)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def request_attachment_upload(id: str, name: str, mime: str, size: int):
    """Step 1 of attaching a file: the server checks the file and answers with a one-use upload token and URL."""
    def run():
        c = _company()
        conv = name_arg(id)
        out = messages.request_upload(c.company, conv, c.user, name, mime, int(size or 0))
        out["upload_url"] = ("/api/method/reckon_sales_agent.api_v1_conversations_messages.upload_attachment"
                             f"?id={conv}&upload={out['upload']}")
        return out

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def upload_attachment(id: str, upload: str):
    """Step 2: the file's bytes (the request body). They go straight to the Company's Google Drive."""
    def run():
        c = _company()
        data = frappe.request.get_data(cache=False) or b""
        if len(data) > messages.REPLY_FILE_MAX:
            raise ValidationFailed("A file is empty or larger than 10 MB.")
        messages.store_upload(c.company, name_arg(id), c.user, str(upload or "")[:80], data)
        return {"stored": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def confirm_attachment(id: str, upload: str):
    """Step 3: the reference the screen sends with the reply."""
    return respond(lambda: messages.confirm_upload(_company().company, name_arg(id), _company().user, str(upload or "")[:80]))


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
@_require_role("view")
def get_attachment(id: str, message: str, file: str):
    """Send one attachment of a message the person may see, from the Company's Drive, as a download."""
    def run():
        c = _company()
        conv = name_arg(id)
        permissions.assert_can(c, "view", conv)
        row = frappe.db.get_value("Sales Chat Message", name_arg(message),
                                  ["company", "conversation", "private", "attachments_json"], as_dict=True)
        if not row or row.company != c.company or row.conversation != conv or (row.private and c.role == "viewer"):
            raise PermissionDenied("You do not have permission to open this file.")
        item = next((a for a in messages.attachments_from(row.attachments_json) if a.drive_file_id == str(file)), None)
        if item is None or item.scan_state == "Blocked":
            raise PermissionDenied("You do not have permission to open this file.")
        return item.name, messages.read_file(c.company, item.drive_file_id)

    answer = respond(run)
    if not answer.get("ok"):
        return answer
    frappe.local.response.filename, frappe.local.response.filecontent = answer["data"]
    frappe.local.response.type = "download"
