"""Customer-record lookups of the Support assistant (data skills): the Desk screen's API. Owner: data-skills lane.

Same style as ``api_v1_conversations_ai``: GET reads, POST writes, the Company comes from the signed-in person on the server
(no function takes one), plain sentences for every error, ``{ok, data | error}`` responses and a rate limit on every call.
The rules live in ``conversations.assistant.data_admin``. The test question calls a model, so it is limited more tightly and
counts in the Company's support AI limit like the other assistant tests.
"""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError, ValidationFailed
from reckon_sales_agent.conversations import i18n
from reckon_sales_agent.conversations.i18n import Msg

READ_LIMIT = {"limit": 240, "seconds": 60}
WRITE_LIMIT = {"limit": 60, "seconds": 60}
AI_LIMIT = {"limit": 30, "seconds": 60}


def _require_user(action: str = "view"):
    """The signed-in person's context (Company and role read on the server); refuses anyone without the right."""
    from reckon_sales_agent.conversations import permissions

    c = permissions.user_ctx()
    permissions.assert_can(c, action)
    return c


def _company(ctx) -> str:
    """The Company of the signed-in person. Never taken from the request."""
    return ctx.company


def _admin():
    from reckon_sales_agent.conversations.assistant import data_admin

    return data_admin


def respond(fn):
    try:
        return {"ok": True, "data": fn()}
    except PermissionDenied as exc:
        frappe.local.response["http_status_code"] = 403
        return {"ok": False, "error": i18n.shown(exc.message_for_user)}
    except SalesAgentError as exc:
        return {"ok": False, "error": i18n.shown(exc.message_for_user)}
    except frappe.PermissionError:
        frappe.local.response["http_status_code"] = 403
        return {"ok": False, "error": i18n.shown("You do not have permission to do this.")}
    except frappe.ValidationError as exc:
        return {"ok": False, "error": i18n.shown(str(exc)[:300] or "Please check what you entered.")}


def parse(value: Any, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            raise ValidationFailed("The request is not valid.") from None
    return value


def name_arg(value: Any, what: str) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 140:
        raise ValidationFailed(Msg("Choose a {0}.", what))
    return text


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_data_skills():
    """Every lookup, whether it is on for the signed-in person's Company, its allowed details and today's use."""
    def run():
        c = _require_user("reply")
        return _admin().list_skills(_company(c), c)

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_data_lookups(limit: int = 30):
    """The last lookups of the signed-in person's Company (ids, codes and counts only), newest first."""
    def run():
        c = _require_user("reply")
        return _admin().recent_lookups(_company(c), c, limit)

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def get_contact_orders(conversation: str):
    """Recent orders and delivery status of a conversation's verified contact, for the conversation side panel.
    Read only, at most 10 orders, no address, nothing about another customer or Company."""
    def run():
        c = _require_user("reply")
        result = _admin().contact_orders(_company(c), c, name_arg(conversation, "conversation"))
        # The pure module holds English sentences; translate the one shown in the panel for the person's language.
        if isinstance(result, dict) and result.get("message"):
            result["message"] = frappe._(result["message"])
        return result

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def save_data_skill(skill: str, data: Any = None, confirm: str | None = None):
    """Switch one lookup on or off and choose its details and limits. Answers without approval need an admin and a typed phrase."""
    def run():
        c = _require_user()
        return _admin().save_skill(_company(c), c, name_arg(skill, "lookup"), parse(data, {}) or {}, confirm)

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def try_data_question(question: str, conversation: str | None = None):
    """Show what the assistant would do with a question about a customer's own records. Sends and changes nothing."""
    def run():
        c = _require_user()
        return _admin().try_question(_company(c), c, question, str(conversation).strip()[:140] if conversation else None)

    return respond(run)
