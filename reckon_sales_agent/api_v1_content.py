"""Social Content API: plan, write, approve, schedule and publish posts for several channels (docs/content-agent/contracts.md).

Sequence for every endpoint: authenticate, check the role, resolve the Company on the server (no endpoint accepts a
Company from the browser), validate the request, then call the ``ContentService``, which re-checks Company ownership,
permission, approval fingerprint and the publishing rules. Reads are GET, writes are POST.

Who may do what:
* Any Sales Agent user (writer): see everything of the Company, create and edit drafts, send them for approval, duplicate,
  use the library, save templates and hashtag sets, keep the idea board.
* Admins and managers only: approve, send back, schedule, publish now, cancel, move an approved post, mark a by-hand post
  as posted.

Nothing here returns a token, a signed address, a Drive file id or a file. The service comes from ``default_content_service()``
so tests can replace it. Errors are plain-language Frappe errors; a stable code for the screen is put in the response key
``content_error_code`` (never shown to people).
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError

USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
CHANNEL_CHOICES = ("facebook", "instagram", "linkedin", "x", "whatsapp_status", "tiktok", "youtube_shorts",
                   "email_newsletter", "blog")


# --------------------------------------------------------------------------- seams (replaced in tests)

def default_content_service():
    """The content service wired to Frappe. Imported here so this module loads without the publishing stack in tests."""
    from reckon_sales_agent.content_studio.items import default_service

    return default_service()


def _deps():
    return default_content_service().d


def _company() -> str:
    from reckon_sales_agent.tenant import current_company

    return current_company()


def _user() -> str:
    return frappe.session.user


def _roles() -> set[str]:
    return set(frappe.get_roles())


def _is_manager() -> bool:
    return _user() == "Administrator" or bool(_roles() & MANAGER_ROLES)


def _is_user() -> bool:
    return _is_manager() or bool(_roles() & USER_ROLES)


# --------------------------------------------------------------------------- guards and helpers

def _require_user() -> None:
    if not _is_user():
        frappe.throw(_("You do not have access to Social Content Agent."), frappe.PermissionError)


def _require_manager() -> None:
    if not _is_manager():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _set_code(code: str) -> None:
    try:
        frappe.local.response["content_error_code"] = code
    except Exception:  # noqa: BLE001 - no response object (a script or a test): the plain message still goes out
        pass


def _call(fn, *args, **kwargs):
    """Run a service call; show only the plain-language message of a typed error."""
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        _set_code(exc.code)
        frappe.throw(_(exc.message_for_user), frappe.PermissionError)
    except SalesAgentError as exc:
        _set_code(exc.code)
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _text(value: Any, limit: int) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _page(page: Any, page_size: Any) -> tuple[int, int]:
    try:
        number, size = int(page or 1), int(page_size or 25)
    except (TypeError, ValueError):
        frappe.throw(_("Choose a page number."), frappe.ValidationError)
    return max(1, min(number, 10000)), max(1, min(size, 100))


def _flag(value: Any) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        frappe.throw(_("That version number is not valid."), frappe.ValidationError)
        return 0


def _commit(result):
    frappe.db.commit()
    return result


def _channel(value: Any) -> str:
    text = _text(value, 40)
    if text and text not in CHANNEL_CHOICES:
        frappe.throw(_("Choose where to post from the list."), frappe.ValidationError)
    return text


# --------------------------------------------------------------------------- reads

@frappe.whitelist(methods=["GET"])
def hub_summary() -> dict:
    """Today at a glance for the Content Hub."""
    _require_user()
    from reckon_sales_agent.content_studio import plan

    return _call(plan.hub_summary, default_content_service(), _company(), _user())


@frappe.whitelist(methods=["GET"])
def channel_rules() -> dict:
    """The one table of length, hashtag, link and media rules per channel (the composer's previews use it)."""
    _require_user()
    _company()  # the caller must belong to a Company, like every other endpoint here
    from reckon_sales_agent.content_studio import channel_rules as cr

    return {"channels": cr.public_rules()}


@frappe.whitelist(methods=["GET"])
def list_ideas(status: str | None = None, page: int = 1, page_size: int = 25) -> dict:
    _require_user()
    from reckon_sales_agent.content_studio import plan

    number, size = _page(page, page_size)
    return _call(plan.list_ideas, _deps(), _company(), _user(), _text(status, 20), number, size)


@frappe.whitelist(methods=["GET"])
def list_items(status: str | None = None, channel: str | None = None, campaign: str | None = None, q: str | None = None,
               page: int = 1, page_size: int = 25) -> dict:
    _require_user()
    number, size = _page(page, page_size)
    return _call(default_content_service().list_items, _company(), _user(), _text(status, 30), _channel(channel),
                 _text(campaign, 140), _text(q, 100), number, size)


@frappe.whitelist(methods=["GET"])
def get_item(item: str) -> dict:
    _require_user()
    return _call(default_content_service().get_item, _company(), _user(), _text(item, 140))


@frappe.whitelist(methods=["GET"])
def calendar(start: str, end: str, channel: str | None = None, campaign: str | None = None) -> dict:
    _require_user()
    return _call(default_content_service().calendar, _company(), _user(), _text(start, 40), _text(end, 40),
                 _channel(channel), _text(campaign, 140))


@frappe.whitelist(methods=["GET"])
def library(kind: str = "all", q: str | None = None, page: int = 1, page_size: int = 25) -> dict:
    _require_user()
    from reckon_sales_agent.content_studio import library as lib

    number, size = _page(page, page_size)
    return _call(lib.library, _deps(), _company(), _user(), _text(kind, 20) or "all", _text(q, 100), number, size)


# --------------------------------------------------------------------------- writes: items

@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def create_item(title: str, language: str = "English", campaign: str | None = None, idea: str | None = None,
                template: str | None = None, objective: str | None = None, notes: str | None = None,
                planned_at: str | None = None, variants: Any = None) -> dict:
    _require_user()
    return _commit(_call(default_content_service().create_item, _company(), _user(), _text(title, 140),
                         _text(language, 20) or "English", _text(campaign, 140), _text(idea, 140), _text(template, 140),
                         _text(objective, 300), _text(notes, 2000), _text(planned_at, 40) or None, variants))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def update_item(item: str, title: str | None = None, language: str | None = None, campaign: str | None = None,
                objective: str | None = None, notes: str | None = None, planned_at: str | None = None,
                variants: Any = None) -> dict:
    _require_user()
    return _commit(_call(default_content_service().update_item, _company(), _user(), _text(item, 140),
                         None if title is None else _text(title, 140), None if language is None else _text(language, 20),
                         None if campaign is None else _text(campaign, 140),
                         None if objective is None else _text(objective, 300), None if notes is None else _text(notes, 2000),
                         None if planned_at is None else _text(planned_at, 40), variants))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def attach_media(item: str, asset: str, revision: int, channel: str | None = None) -> dict:
    _require_user()
    try:
        number = int(revision)
    except (TypeError, ValueError):
        number = 0
    if number < 1:
        frappe.throw(_("Choose which version of the picture to use."), frappe.ValidationError)
    return _commit(_call(default_content_service().attach_media, _company(), _user(), _text(item, 140), _text(asset, 140),
                         number, _channel(channel)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def request_media(item: str, kind: str, confirm: int = 0) -> dict:
    """Ask Media Studio for a picture. Without ``confirm`` it only returns the estimate; nothing is made or charged."""
    _require_user()
    return _commit(_call(default_content_service().request_media, _company(), _user(), _text(item, 140), _text(kind, 20),
                         _flag(confirm)))


@frappe.whitelist(methods=["GET"])
def get_media_request(item: str, job_id: str) -> dict:
    """How a picture asked for from this post is doing: working, ready (with the pictures and quality notes) or failed."""
    _require_user()
    return _call(default_content_service().get_media_request, _company(), _user(), _text(item, 140), _text(job_id, 140))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def retry_media_request(item: str, job_id: str, confirm: int = 0) -> dict:
    """Ask again for a picture that did not work. A new request, so it shows the cost first and needs ``confirm``."""
    _require_user()
    return _commit(_call(default_content_service().retry_media_request, _company(), _user(), _text(item, 140),
                         _text(job_id, 140), _flag(confirm)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def close_media_request(item: str, job_id: str) -> dict:
    """The picture was used or dismissed: it no longer comes back in ``pending_media_requests`` after a reload."""
    _require_user()
    return _commit(_call(default_content_service().close_media_request, _company(), _user(), _text(item, 140),
                         _text(job_id, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def submit_for_approval(item: str) -> dict:
    _require_user()
    return _commit(_call(default_content_service().submit_for_approval, _company(), _user(), _text(item, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def reject_item(item: str, comment: str | None = None) -> dict:
    _require_manager()
    return _commit(_call(default_content_service().reject_item, _company(), _user(), _text(item, 140), _text(comment, 500)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def approve_item(item: str, revision: int, comment: str | None = None, reviewed: int = 0) -> dict:
    """Approve the exact revision the person looked at (``revision``)."""
    _require_manager()
    return _commit(_call(default_content_service().approve_item, _company(), _user(), _text(item, 140), revision,
                         _text(comment, 500), _flag(reviewed)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def schedule_item(item: str, when: str) -> dict:
    _require_manager()
    return _commit(_call(default_content_service().schedule_item, _company(), _user(), _text(item, 140), _text(when, 40)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def publish_now(item: str) -> dict:
    _require_manager()
    return _commit(_call(default_content_service().publish_now, _company(), _user(), _text(item, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def reschedule(item: str, when: str, revision: int | None = None, modified: str | None = None) -> dict:
    """Move a post to another time. Managers move approved posts; writers may move the plan time of a draft.
    ``revision`` and ``modified`` (what the page last saw) make a stale move fail with ``content_stale``."""
    _require_user()
    return _commit(_call(default_content_service().reschedule, _company(), _user(), _text(item, 140), _text(when, 40),
                         None if revision in (None, "") else _int(revision), _text(modified, 40) or None))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def cancel_item(item: str) -> dict:
    """Managers cancel any post that is not finished; a writer may cancel a draft they made."""
    _require_user()
    return _commit(_call(default_content_service().cancel_item, _company(), _user(), _text(item, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def duplicate_item(item: str) -> dict:
    _require_user()
    return _commit(_call(default_content_service().duplicate_item, _company(), _user(), _text(item, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def mark_posted(item: str, channel: str, url: str | None = None) -> dict:
    """A manager says a by-hand post was posted (and may give its link)."""
    _require_manager()
    return _commit(_call(default_content_service().mark_posted, _company(), _user(), _text(item, 140), _channel(channel),
                         _text(url, 500)))


# --------------------------------------------------------------------------- writes: library and ideas

@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def save_template(name: str, kind: str, body: str, channels: Any = None, language: str = "English", tags: Any = None,
                  template: str | None = None) -> dict:
    _require_user()
    from reckon_sales_agent.content_studio import templates

    return _commit(_call(templates.save_template, _deps(), _company(), _user(), _text(name, 140), _text(kind, 20),
                         _text(body, 10001), channels, _text(language, 20) or "English", tags, _text(template, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def save_hashtag_set(name: str, tags: Any, channel: str | None = None, language: str = "English",
                     hashtag_set: str | None = None) -> dict:
    _require_user()
    from reckon_sales_agent.content_studio import templates

    return _commit(_call(templates.save_hashtag_set, _deps(), _company(), _user(), _text(name, 140), tags, _channel(channel),
                         _text(language, 20) or "English", _text(hashtag_set, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def copy_library_entry(kind: str, id: str) -> dict:
    """Copy a template or hashtag set so it can be changed without touching the shared one."""
    _require_user()
    from reckon_sales_agent.content_studio import templates

    return _commit(_call(templates.copy_entry, _deps(), _company(), _user(), _text(kind, 20), _text(id, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def delete_library_entry(kind: str, id: str) -> dict:
    _require_manager()
    from reckon_sales_agent.content_studio import templates

    return _commit(_call(templates.delete_entry, _deps(), _company(), _user(), _text(kind, 20), _text(id, 140)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def create_idea(title: str, angle: str | None = None, why_now: str | None = None, theme: str | None = None,
                suggested_channels: Any = None, suggested_format: str | None = None, campaign: str | None = None,
                planned_date: str | None = None) -> dict:
    _require_user()
    from reckon_sales_agent.content_studio import plan

    return _commit(_call(plan.create_idea, _deps(), _company(), _user(), _text(title, 140), _text(angle, 500),
                         _text(why_now, 500), _text(theme, 100), suggested_channels, _text(suggested_format, 100),
                         _text(campaign, 140), _text(planned_date, 10)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def set_idea_status(idea: str, status: str) -> dict:
    _require_user()
    from reckon_sales_agent.content_studio import plan

    return _commit(_call(plan.set_idea_status, _deps(), _company(), _user(), _text(idea, 140), _text(status, 20)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def update_idea(idea: str, status: str) -> dict:
    """The Ideas page's name for set_idea_status (same rules, same reply)."""
    _require_user()
    from reckon_sales_agent.content_studio import plan

    return _commit(_call(plan.set_idea_status, _deps(), _company(), _user(), _text(idea, 140), _text(status, 20)))
