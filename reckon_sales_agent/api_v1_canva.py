"""Canva API (contracts.md section 14, RSA-805): connect Canva, open an approved picture in Canva, bring the result back.

Sequence for every endpoint: authenticate, check the role, resolve the Company on the server (no endpoint accepts a
Company from the browser), validate the request, then call the ``CanvaService``. The service re-checks Company
ownership and permission. Errors are the typed ``SalesAgentError``s; only their plain-language text reaches the browser.

Who may do what (decided here, per RSA-805):
* Connect, disconnect and bring back: Sales Agent admins and managers (the people who may approve media), because
  bringing back adds a new version that then needs approval, and a connection belongs to the whole business.
* Open an edit link, list designs, see the connection: any Sales Agent user, for their own Company's designs. Editing
  starts only from an approved picture; the service refuses anything else.

Nothing here returns a token or a stored Canva address. The only Canva address a browser ever gets is the fresh
``edit_url`` from ``get_edit_link``, and only if it is an https address on Canva's own domain.

The service comes from ``default_canva_service()`` so tests can replace it.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, urlparse

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from werkzeug.wrappers import Response

from reckon_sales_agent.contracts import PermissionDenied, SalesAgentError

LANDING = "/desk/media-studio"
USER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
FORMATS = ("png", "jpg", "mp4")
_NAME = re.compile(r"^(?!.*\.\.)[\w\-. :]{1,140}$")
_SECRET_KEY = re.compile(r"url|token|secret|password|key|link", re.I)
_CANVA_HOSTS = ("canva.com", "canva.cn")


# --------------------------------------------------------------------------- seams (replaced in tests)


def default_canva_service():
    """The Canva service. Imported here so this module loads without the Canva package (tests inject a fake)."""
    from reckon_sales_agent.media.canva.service import build_canva_service

    return build_canva_service()


def _service():
    """The service for a real action. Not set up on this site: the plain message as a clean validation error."""
    try:
        return default_canva_service()
    except SalesAgentError as exc:
        frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _service_or_none():
    """The service for a read-only page-load call, or None when Canva is not set up. Never throws for that reason."""
    from reckon_sales_agent.media.canva.ports import CanvaNotConfigured

    try:
        return default_canva_service()
    except CanvaNotConfigured:
        return None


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
        frappe.throw(_("You do not have access to Media Studio."), frappe.PermissionError)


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
        frappe.throw(_("Choose which version of the picture to edit."), frappe.ValidationError)
    return number


def _dump(view: Any) -> dict:
    return view.model_dump(mode="json") if hasattr(view, "model_dump") else dict(view)


def _connection_view(view: Any) -> dict:
    data = _dump(view)
    keep = ("state", "account_label", "plan_hint")
    out = {k: str(data.get(k) or "")[:120] for k in keep}
    out["needs_reconnect"] = out["state"] == "needs_reconnect"
    out["configured"] = True
    out["connected"] = out["state"] == "connected"
    return out


def _design_view(view: Any) -> dict:
    """A design as the page may see it. The stored address is never passed on; only get_edit_link adds a fresh one."""
    data = _dump(view)
    keep = ("name", "source_asset", "source_revision", "status", "created_at", "exported_revision", "result_revision")
    return {k: data.get(k) for k in keep if k in data}


def _safe_edit_url(url: str) -> str:
    parsed = urlparse(str(url or ""))
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in _CANVA_HOSTS):
        return ""
    return str(url)[:2000]


def _redirect(location: str) -> Response:
    return Response("", status=302, headers={"Location": location})


# --------------------------------------------------------------------------- endpoints


@frappe.whitelist(methods=["GET"])
def connection_status() -> dict:
    """The Company's Canva connection in plain words. Never includes tokens."""
    _require_user()
    service = _service_or_none()
    if service is None:       # Canva is optional: a normal answer, never an error or a popup
        return {"configured": False, "connected": False, "state": "not_connected", "account_label": "", "plan_hint": "",
                "needs_reconnect": False, "message": _("Canva is not set up on this site yet.")}
    return _connection_view(_call(service.connection_status, _company(), _user()))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=300)
def start_oauth() -> dict:
    """The Canva sign-in address for this Company. The browser follows it."""
    _require_manager()
    url = _call(_service().start_oauth, _company(), _user())
    safe = _safe_edit_url(url)
    if not safe:
        frappe.throw(_("Canva could not be reached right now. Try again in a minute."), frappe.ValidationError)
    return {"url": safe}


@frappe.whitelist(methods=["GET"])
def oauth_callback(code: str | None = None, state: str | None = None, error: str | None = None, **kwargs):
    """Where Canva sends the person back. The service checks the signed state; the Company is never taken from here."""
    if error or not code or not state:
        return _redirect(f"{LANDING}?canva_error={quote(str(_('Canva was not connected.')))}")
    if not _is_manager():
        return _redirect(f"{LANDING}?canva_error={quote(str(_('You cannot connect Canva.')))}")
    try:
        _company()  # the signed-in person must belong to exactly one Company
        default_canva_service().finish_oauth(state, code)
    except SalesAgentError as exc:
        frappe.db.rollback()
        return _redirect(f"{LANDING}?canva_error={quote(exc.message_for_user[:200])}")
    except Exception:  # noqa: BLE001 - whatever failed, the person gets plain words and the page they came from
        frappe.db.rollback()
        return _redirect(f"{LANDING}?canva_error={quote(str(_('Canva was not connected.')))}")
    frappe.db.commit()
    return _redirect(f"{LANDING}?canva=connected")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=300)
def disconnect() -> dict:
    """Disconnect Canva. Designs stay in the person's Canva account; nothing is deleted there."""
    _require_manager()
    view = _call(_service().disconnect, _company(), _user())
    frappe.db.commit()
    return _connection_view(view)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def edit_in_canva(asset: str, revision: int) -> dict:
    """Send one approved picture to Canva as a new design. The original is never replaced."""
    _require_user()
    asset = _clean_name(asset, "a picture")
    number = _revision(revision)
    view = _call(_service().edit_in_canva, _company(), _user(), asset, number)
    frappe.db.commit()
    return _design_view(view)


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=3600)
def get_edit_link(design: str) -> dict:
    """A fresh link to open one design in Canva. Shown only now, never stored by the page."""
    _require_user()
    design = _clean_name(design, "a design")
    view = _call(_service().get_edit_link, _company(), _user(), design)
    out = _design_view(view)
    url = _safe_edit_url(_dump(view).get("edit_url", ""))
    if not url:
        frappe.throw(_("Canva did not give a link to open. Try again in a minute."), frappe.ValidationError)
    out["edit_url"] = url
    return out


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def bring_back(design: str, format: str = "png") -> dict:  # noqa: A002 - the browser sends "format"
    """Bring the design back as a NEW version of the picture. It then waits for approval; nothing is posted."""
    _require_manager()
    design = _clean_name(design, "a design")
    fmt = str(format or "").strip().lower()
    if fmt == "jpeg":
        fmt = "jpg"
    if fmt not in FORMATS:
        frappe.throw(_("Choose the picture type: PNG, JPG or MP4."), frappe.ValidationError)
    result = _call(_service().bring_back, _company(), _user(), design, fmt)
    frappe.db.commit()
    if not isinstance(result, dict):
        result = _dump(result)
    return {k: v for k, v in result.items() if not _SECRET_KEY.search(str(k)) and isinstance(v, (str, int, float, bool))}


@frappe.whitelist(methods=["GET"])
def list_designs(asset: str | None = None) -> list[dict]:
    """The Company's Canva designs, newest first, optionally for one picture. No addresses."""
    _require_user()
    asset = _clean_name(asset, "a picture") if asset else None
    service = _service_or_none()
    if service is None:
        return []
    rows = _call(service.list_designs, _company(), _user(), asset) or []
    return [_design_view(d) for d in rows][:100]
