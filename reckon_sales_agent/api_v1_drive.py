"""Google Drive connection API (RSA-601/602/609 backend). Tokens never leave the server.

Sequence for every endpoint: authenticate, check the role, resolve the Company on the server (never from the
request, except for platform staff, who name it), then act. The OAuth callback additionally requires the signed
state to match the signed-in person and Company.
"""

from __future__ import annotations

import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from werkzeug.wrappers import Response

from reckon_sales_agent.contracts.errors import SalesAgentError
from reckon_sales_agent.tenant import current_company

LANDING = "/desk/drive-connection"


def _status_text(state: str) -> str:
    return {
        "connected": _("Google Drive is connected."),
        "expired": _("The Google Drive connection has expired. Please reconnect."),
        "revoked": _("Google Drive access was removed. Please reconnect."),
        "missing": _("Google Drive is not connected yet."),
    }[state]


def _require_manager() -> None:
    from reckon_sales_agent.api_studio import _can_manage

    if not _can_manage():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _plain(exc: SalesAgentError):
    """Turn a typed storage error into a Frappe message that shows only the plain-language text."""
    frappe.db.rollback()
    frappe.throw(exc.message_for_user, frappe.ValidationError)


def _status_payload(company: str) -> dict:
    from reckon_sales_agent.storage.credentials import CredentialManager
    from reckon_sales_agent.storage.frappe_adapters import FrappeConnectionRepo

    repo = FrappeConnectionRepo()
    state = CredentialManager(repo, lambda t: t).status(company)
    record = repo.get(company)
    return {
        "state": state,
        "message": str(_status_text(state)),
        "account": record.tokens.account if record and record.tokens else "",
        "root_selected": bool(record and record.root_folder_id),
        "root_folder_name": record.root_folder_name if record else "",
        "needs_reconnect": state in ("expired", "revoked"),
    }


_PUBLIC_KEY = re.compile(r"^[A-Za-z0-9_\-]{10,120}$")
_PUBLIC_ID = re.compile(r"^[A-Za-z0-9_\-.]{6,200}$")
_APP_NUMBER = re.compile(r"^\d{4,20}$")


@frappe.whitelist(methods=["GET"])
def get_picker_config() -> dict:
    """What the page needs to open Google's folder Picker: three PUBLIC values, or all empty when it is not set up.

    ``picker_key`` is a browser key restricted to this site's address in the Google console, ``client_id`` is the public
    sign-in client number and ``app_id`` is the Google project number. No client secret, token or refresh token is ever
    returned. With no values the page offers 'Use a new Reckon Sales Agent folder' only.
    """
    _require_manager()
    current_company()  # the Company comes from the session, never the browser
    from reckon_sales_agent.storage.frappe_adapters import conf_value

    key, client, app = conf_value("rsa_google_picker_key"), conf_value("rsa_google_client_id"), conf_value("rsa_google_app_id")
    ok = bool(_PUBLIC_KEY.match(key) and _PUBLIC_ID.match(client) and _APP_NUMBER.match(app))
    return {"enabled": ok, "picker_key": key if ok else "", "client_id": client if ok else "", "app_id": app if ok else ""}


@frappe.whitelist(methods=["GET"])
def connection_status() -> dict:
    """The Company's Drive connection in plain words. Never includes tokens."""
    return _status_payload(current_company())


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=300)
def start_oauth() -> dict:
    """The Google sign-in address for this Company. The browser follows it; no secrets are returned."""
    _require_manager()
    company = current_company()
    from reckon_sales_agent.storage.frappe_adapters import build_oauth

    return {"url": build_oauth().start(company, frappe.session.user)}


@frappe.whitelist(methods=["GET"])
def oauth_callback(code: str | None = None, state: str | None = None, error: str | None = None, **kwargs):
    """Where Google sends the person back. The signed state must match this session's user and Company."""
    if error or not code:
        return _redirect(f"{LANDING}?drive_error={quote(str(_('Google Drive was not connected.')))}")
    try:
        _require_manager()
        company = current_company()
        from reckon_sales_agent.storage.frappe_adapters import build_oauth

        build_oauth().finish(state or "", code, frappe.session.user, company)
    except SalesAgentError as exc:
        frappe.db.rollback()
        return _redirect(f"{LANDING}?drive_error={quote(exc.message_for_user[:200])}")
    except frappe.PermissionError:
        frappe.db.rollback()
        return _redirect(f"{LANDING}?drive_error={quote(str(_('You cannot connect Google Drive.')))}")
    frappe.db.commit()
    return _redirect(f"{LANDING}?drive=connected")


@frappe.whitelist(methods=["POST"])
def select_root_folder(folder_id: str | None = None) -> dict:
    """Choose the folder everything is saved under: an existing one (picked in Google) or a new 'Reckon Sales Agent'."""
    _require_manager()
    company = current_company()
    from reckon_sales_agent.storage.frappe_adapters import build_service

    try:
        ref = build_service().select_root(company, (folder_id or "").strip() or None)
    except SalesAgentError as exc:
        _plain(exc)
    frappe.db.commit()
    return {"root_folder_name": ref.name, **_status_payload(company)}


@frappe.whitelist(methods=["POST"])
def disconnect() -> dict:
    """Disconnect Google Drive: tokens are deleted here and the grant is revoked at Google. Files stay in Drive."""
    _require_manager()
    company = current_company()
    from reckon_sales_agent.storage.frappe_adapters import FrappeConnectionRepo, FrappeFolderRepo

    repo = FrappeConnectionRepo()
    record = repo.get(company)
    token = (record.tokens.refresh_token or record.tokens.access_token) if record and record.tokens else ""
    repo.clear(company)
    FrappeFolderRepo().delete_all(company)
    frappe.db.commit()
    if token:
        try:
            from reckon_sales_agent.storage.drive_client import revoke

            revoke(token)
        except Exception:  # noqa: BLE001 - best effort; the local tokens are already gone
            pass
    return _status_payload(company)


def _redirect(location: str) -> Response:
    return Response("", status=302, headers={"Location": location})
