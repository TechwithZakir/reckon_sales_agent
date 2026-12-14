"""Publishing API (design 15.5, Phase 5): plan, approve, schedule, cancel and watch posts of approved pictures.

Sequence for every endpoint: authenticate, check the role, resolve the Company on the server (no endpoint accepts a
Company from the browser), validate the request, then call the ``PublishingService`` (which re-checks Company ownership,
permission and approval). Reads are GET, writes are POST.

Who may do what:
* Any Sales Agent user: see posts and accounts, write a draft, send it for approval.
* Admins and managers only: publish now, schedule, cancel, try again (this is the approval of the post), see metrics.

Nothing here returns a token, a signed address or a file. The service comes from ``default_publish_service()`` so tests
can replace it. Endpoints (all under ``/api/method/reckon_sales_agent.api_v1_publish.``):
``list_channels`` GET, ``list_publications`` GET, ``get_publication`` GET, ``create_publication`` POST,
``submit_publication`` POST, ``publish_now`` POST, ``schedule_publication`` POST, ``cancel_publication`` POST,
``retry_publication`` POST, ``get_publishing_metrics`` GET.
"""

from __future__ import annotations

import re
from typing import Any

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError

USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
_NAME = re.compile(r"^(?!.*\.\.)[\w\-. :]{1,140}$")
STATUS_CHOICES = ("draft", "pending_approval", "approved", "scheduled", "publishing", "published", "failed", "cancelled")


# --------------------------------------------------------------------------- seams (replaced in tests)

def default_publish_service():
    """The publishing service. Imported here so this module loads without Drive or social code (tests inject a fake)."""
    from reckon_sales_agent.media.publishing.service import build_publishing_service

    return build_publishing_service()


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
        frappe.throw(_("You do not have access to publishing."), frappe.PermissionError)


def _require_manager() -> None:
    if not _is_manager():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _call(fn, *args, **kwargs):
    """Run a service call; show only the plain-language message of a typed error."""
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        frappe.throw(_(exc.message_for_user), frappe.PermissionError)
    except SalesAgentError as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _clean_name(value: Any, what: str) -> str:
    text = str(value or "").strip()
    if not _NAME.match(text):
        frappe.throw(_("Choose {0} from the list.").format(_(what)), frappe.ValidationError)
    return text


def _revision(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    if number < 1 or number > 10000:
        frappe.throw(_("Choose which version of the picture to post."), frappe.ValidationError)
    return number


def _text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _commit(result):
    frappe.db.commit()
    return result


# --------------------------------------------------------------------------- endpoints

@frappe.whitelist(methods=["GET"])
def list_channels() -> list[dict]:
    """The Company's connected accounts the page may offer, with their channel. No tokens."""
    _require_user()
    company = _company()
    rows = frappe.get_all("Sales Social Account", filters={"company": company, "enabled": 1},
                          fields=["name", "account_name", "platform"], order_by="account_name asc", limit_page_length=100)
    out = [{"account": r.name, "label": r.account_name, "channel": r.platform} for r in rows
           if r.platform in ("Facebook Page", "LinkedIn")]
    if frappe.conf.get("rsa_publish_allow_fake"):
        out.append({"account": "", "label": "Test posting (nothing is sent)", "channel": "Fake (test only)"})
    return out


@frappe.whitelist(methods=["GET"])
def list_publications(status: str | None = None, asset: str | None = None) -> list[dict]:
    """The Company's posts, newest first."""
    _require_user()
    if status and status not in STATUS_CHOICES:
        frappe.throw(_("Choose a status from the list."), frappe.ValidationError)
    asset = _clean_name(asset, "a picture") if asset else None
    return _call(default_publish_service().list, _company(), _user(), status or None, asset)


@frappe.whitelist(methods=["GET"])
def get_publication(publication: str) -> dict:
    _require_user()
    return _call(default_publish_service().get, _company(), _user(), _clean_name(publication, "a post"))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def create_publication(asset: str, revision: int, channel: str, caption: str, account: str = "",
                       link_url: str = "", alt_text: str = "") -> dict:
    """Write a draft post for one picture version. Nothing is sent."""
    _require_user()
    view = _call(default_publish_service().create, _company(), _user(), _clean_name(asset, "a picture"),
                 _revision(revision), _text(channel, 40), _text(account, 140), _text(caption, 5000), _text(link_url, 500),
                 _text(alt_text, 1000))
    return _commit(view)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def submit_publication(publication: str) -> dict:
    """Ask a manager to approve the draft."""
    _require_user()
    return _commit(_call(default_publish_service().submit, _company(), _user(), _clean_name(publication, "a post")))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def publish_now(publication: str) -> dict:
    """Approve and send now. Works only for an approved picture version."""
    _require_manager()
    return _commit(_call(default_publish_service().publish_now, _company(), _user(), _clean_name(publication, "a post")))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def schedule_publication(publication: str, scheduled_for: str) -> dict:
    """Approve and send at a later time (``YYYY-MM-DD HH:MM`` in the site's time zone)."""
    _require_manager()
    try:
        when = frappe.utils.get_datetime(str(scheduled_for or "")).timestamp()
    except Exception:  # noqa: BLE001 - any parse problem is the person's to fix
        frappe.throw(_("Choose a date and time in the future."), frappe.ValidationError)
    return _commit(_call(default_publish_service().schedule, _company(), _user(), _clean_name(publication, "a post"), when))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=3600)
def cancel_publication(publication: str) -> dict:
    _require_manager()
    return _commit(_call(default_publish_service().cancel, _company(), _user(), _clean_name(publication, "a post")))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def retry_publication(publication: str, confirm_not_posted: int = 0) -> dict:
    """Try a failed post again. If the outcome was unknown, ``confirm_not_posted=1`` says the person checked the channel."""
    _require_manager()
    return _commit(_call(default_publish_service().retry, _company(), _user(), _clean_name(publication, "a post"),
                         bool(int(confirm_not_posted or 0))))


@frappe.whitelist(methods=["GET"])
def get_publishing_metrics() -> dict:
    """Counts for this Company: by status, failures in the last day, overdue scheduled posts."""
    _require_manager()
    return _call(default_publish_service().metrics, _company())
