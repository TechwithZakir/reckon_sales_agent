"""Help Center API (CA4): the Desk pages' calls, and the few public calls the portal makes (search, feedback, sitemap).

Same style as the other ``api_v1_*`` files: GET reads, POST writes, the Company comes from the signed-in user on the server
(no function takes one), plain sentences for every error, ``{ok, data | error}`` responses, a rate limit on every call.
The rules live in ``conversations.helpcenter`` (``admin``, ``articles``, ``portals``, ``search``, ``feedback``, ``seo``).
The public calls take a help center address (the slug) only: the Company is read from that help center on the server and
nothing about another Company is ever returned.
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
IMPORT_LIMIT = {"limit": 20, "seconds": 300}
ARTICLE_ACTIONS = ("publish", "unpublish", "archive", "submit")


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


def _modules():
    from reckon_sales_agent.conversations.helpcenter import admin, articles

    return admin, articles


# --------------------------------------------------------------------------- helpers


def respond(fn):
    """Run ``fn`` and wrap the result; a typed error becomes one plain sentence (never a trace, token or record)."""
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


# --------------------------------------------------------------------------- desk: help centers and categories


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_portals():
    def run():
        c = _require_user("reply")
        return {"items": _modules()[0].list_portals(_company(c))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def save_portal(data: Any = None, id: str | None = None):
    def run():
        c = _require_user()
        return {"id": _modules()[0].save_portal(_company(c), c, parse(data, {}) or {}, str(id).strip() if id else None)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def set_portal_published(id: str, published: Any = 0):
    def run():
        c = _require_user()
        _modules()[0].set_portal_published(_company(c), c, name_arg(id, "help center"),
                                           str(published).lower() in ("1", "true", "yes"))
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_categories(portal: str):
    def run():
        c = _require_user("reply")
        return {"items": _modules()[0].list_categories_admin(_company(c), name_arg(portal, "help center"))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def save_category(data: Any = None, id: str | None = None):
    def run():
        c = _require_user()
        return {"id": _modules()[0].save_category(_company(c), c, parse(data, {}) or {}, str(id).strip() if id else None)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def delete_category(id: str):
    def run():
        c = _require_user()
        _modules()[0].delete_category(_company(c), c, name_arg(id, "category"))
        return {"done": True}

    return respond(run)


# --------------------------------------------------------------------------- desk: articles


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_articles(portal: str, status: str | None = None, locale: str | None = None, search: str | None = None,
                  start: int = 0, limit: int = 50):
    def run():
        c = _require_user("reply")
        return _modules()[0].list_articles_admin(_company(c), name_arg(portal, "help center"), status, locale, search,
                                                 int(start or 0), int(limit or 50))

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def get_article(id: str):
    def run():
        c = _require_user("reply")
        return _modules()[0].get_article(_company(c), name_arg(id, "article"))

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def save_article(data: Any = None, id: str | None = None):
    def run():
        c = _require_user("reply")
        return {"id": _modules()[1].save_article(_company(c), c.user, parse(data, {}) or {},
                                                 str(id).strip() if id else None)}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def article_action(id: str, action: str):
    def run():
        c = _require_user("reply")
        if action not in ARTICLE_ACTIONS:
            raise ValidationFailed("That action is not available.")
        articles = _modules()[1]
        getattr(articles, {"publish": "publish", "unpublish": "unpublish", "archive": "archive",
                           "submit": "submit_for_review"}[action])(_company(c), name_arg(id, "article"), c.user)
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def delete_article(id: str):
    """Permanently delete an article that was never published (managers). Published ones are archived instead."""
    def run():
        c = _require_user()
        _modules()[0].delete_article(_company(c), c, name_arg(id, "article"))
        return {"done": True}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**WRITE_LIMIT)
def new_translation(id: str, locale: str):
    def run():
        c = _require_user("reply")
        return {"id": _modules()[0].new_translation(_company(c), c.user, name_arg(id, "article"), str(locale or ""))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**READ_LIMIT)
def article_preview(portal: str, markdown: str = ""):
    def run():
        c = _require_user("reply")
        return {"html": _modules()[0].preview(_company(c), name_arg(portal, "help center"), markdown)}

    return respond(run)


@frappe.whitelist(methods=["GET"])
@rate_limit(**READ_LIMIT)
def list_article_versions(id: str):
    def run():
        c = _require_user("reply")
        return {"items": _modules()[0].versions(_company(c), name_arg(id, "article"))}

    return respond(run)


@frappe.whitelist(methods=["POST"])
@rate_limit(**IMPORT_LIMIT)
def import_article(url: str | None = None, text: str | None = None):
    """Read a public page or pasted text and give back a title and Markdown to review. Nothing is saved here."""
    def run():
        c = _require_user("reply")
        admin, company = _modules()[0], _company(c)
        if url and str(url).strip():
            return admin.import_page(company, str(url).strip()[:2000])
        return admin.import_text(company, text or "")

    return respond(run)
