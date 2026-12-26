"""Support assistant API (CA4): settings, knowledge sources, per-inbox mode, test console, review and the agent copilot.

Same style as the other ``api_v1_*`` files: GET reads, POST writes, the Company comes from the signed-in user on the server
(no function takes one), plain sentences for every error, ``{ok, data | error}`` responses, a rate limit on every call.
The rules live in ``conversations.assistant`` (``admin``, ``copilot``, ``usage``). The AI calls (``playground`` and the copilot
calls) are rate limited more tightly and always count in the Company's support AI limit.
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
UPLOAD_LIMIT = {"limit": 20, "seconds": 300}
MAX_UPLOAD = 10 * 1024 * 1024


# --------------------------------------------------------------------------- seams (replaced in tests)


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
    from reckon_sales_agent.conversations.assistant import admin

    return admin


def _copilot():
    from reckon_sales_agent.conversations.assistant import copilot

    return copilot


def _uploaded_file() -> tuple[str, str, bytes] | None:
    """The one uploaded file of the request, read into memory (never saved as a Frappe File or on disk), or None."""
    files = getattr(frappe.request, "files", None)
    item = files.get("file") if files else None
    if not item or not getattr(item, "filename", ""):
        return None
    content = item.stream.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise ValidationFailed("That file is larger than 10 MB.")
    return str(item.filename)[:140], str(getattr(item, "mimetype", "") or "application/octet-stream")[:100], content


# --------------------------------------------------------------------------- helpers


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


# --------------------------------------------------------------------------- settings and usage


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def get_assistant_settings():
    def run():
        c = _require_user("reply")
        return _admin().get_settings(_company(c))

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def save_assistant_settings(data: Any = None, confirm: str | None = None):
    def run():
        c = _require_user()
        return _admin().save_settings(_company(c), c, parse(data, {}) or {}, confirm)

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_inbox_modes():
    def run():
        c = _require_user("reply")
        return {"items": _admin().list_inbox_modes(_company(c))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def set_inbox_mode(inbox: str, mode: str):
    def run():
        c = _require_user()
        _admin().set_inbox_mode(_company(c), c, name_arg(inbox, "inbox"), str(mode or ""))
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def set_whatsapp_inbox(inbox: str, auto: int = 0, trust_new: int = 0, dry_run: int = 1):
    """The owner's WhatsApp switches for one inbox: reply by itself, trust new contacts, test mode."""
    def run():
        c = _require_user()
        flag = lambda v: str(v).lower() in ("1", "true", "yes")  # noqa: E731
        return _admin().set_whatsapp_inbox(_company(c), c, name_arg(inbox, "inbox"), flag(auto), flag(trust_new), flag(dry_run))

    return respond(run)


# --------------------------------------------------------------------------- knowledge


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_sources():
    def run():
        c = _require_user("reply")
        return {"items": _admin().list_sources(_company(c))}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def get_knowledge_summary():
    """Counts, last refresh, sources that need a look and whether search by meaning is on. The Company comes from the
    signed-in person; needs the right to manage the assistant."""
    def run():
        c = _require_user("manage_assistant")
        return _admin().knowledge_overview(_company(c), c)

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**UPLOAD_LIMIT)
def add_source(kind: str, data: Any = None):
    """Add a source. For a document, the file comes in the request (multipart ``file``); it is kept in the Company's own
    Google Drive and only its Drive id is stored."""
    def run():
        c = _require_user()
        upload = _uploaded_file() if kind == "Uploaded document" else None
        return {"id": _admin().add_source(_company(c), c, str(kind or ""), parse(data, {}) or {}, upload)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**UPLOAD_LIMIT)
def crawl_website(url: str, limit: int = 25):
    """Read a whole website into the assistant's sources, one source for each page."""
    def run():
        c = _require_user()
        return _admin().crawl_website(_company(c), c, str(url or ""), limit)

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def reindex_source(id: str):
    def run():
        c = _require_user()
        _admin().reindex(_company(c), c, name_arg(id, "source"))
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def pause_source(id: str, paused: Any = 1):
    def run():
        c = _require_user()
        _admin().set_paused(_company(c), c, name_arg(id, "source"), str(paused).lower() in ("1", "true", "yes"))
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def delete_source(id: str):
    def run():
        c = _require_user()
        _admin().delete_source(_company(c), c, name_arg(id, "source"))
        return {"done": True}

    return respond(run)


# --------------------------------------------------------------------------- test console and review


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def playground(question: str):
    def run():
        c = _require_user()
        return _admin().playground(_company(c), c, question)

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_answers(decision: str | None = None, unreviewed: Any = 0, limit: int = 30):
    def run():
        c = _require_user("reply")
        return {"items": _admin().list_answers(_company(c), decision, str(unreviewed).lower() in ("1", "true", "yes"),
                                               int(limit or 30))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def review_answer(id: str, rating: str, note: str = ""):
    def run():
        c = _require_user()
        _admin().review_answer(_company(c), c, name_arg(id, "answer"), str(rating or ""), note)
        return {"done": True}

    return respond(run)


# --------------------------------------------------------------------------- copilot (never sends)


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def suggest_reply(conversation: str, instruction: str | None = None):
    def run():
        c = _require_user()
        return _copilot().suggest_reply(_company(c), c, name_arg(conversation, "conversation"), (instruction or "")[:400])

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def summarize(conversation: str):
    def run():
        c = _require_user()
        return {"summary": _copilot().summarize(_company(c), c, name_arg(conversation, "conversation"))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def rewrite(text: str, tone: str = ""):
    def run():
        c = _require_user()
        return {"text": _copilot().rewrite(_company(c), c, text, tone)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def translate(text: str, to: str):
    def run():
        c = _require_user()
        return {"text": _copilot().translate(_company(c), c, text, to)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**AI_LIMIT)
def suggest_labels(conversation: str):
    def run():
        c = _require_user()
        return {"labels": _copilot().suggest_labels(_company(c), c, name_arg(conversation, "conversation"))}

    return respond(run)
