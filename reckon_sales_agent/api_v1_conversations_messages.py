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
from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import canned, messages, rules


def _outcome(o) -> dict:
    return {"message": o.message, "status": o.status, "reason": o.reason}


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def send_reply(id: str, text: str, attachments: Any = None, reply_to: str | None = None):
    def run():
        c = _company()
        if parse(attachments, []):
            # Drive-backed uploads for replies arrive with the Drive confirm flow; until then text only.
            raise ValidationFailed("Sending files in a reply is not available yet.")
        return _outcome(messages.send_reply(c.company, name_arg(id), c.user, text, (), reply_to or None))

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
    return respond(lambda: (_ for _ in ()).throw(ValidationFailed("Sending files in a reply is not available yet.")))


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
@_require_role("reply")
def confirm_attachment(id: str, upload: str):
    return respond(lambda: (_ for _ in ()).throw(ValidationFailed("Sending files in a reply is not available yet.")))
