"""Frappe-backed ports for the storage package. Frappe is imported lazily so the rest of the package stays testable.

Every function takes the Company explicitly and filters by it. System writes (``ignore_permissions``) happen only
after the caller resolved and checked the Company.
"""

from __future__ import annotations

import os
import tempfile

from reckon_sales_agent.storage.ports import (
    ConnectionRecord,
    ConnectionRepo,
    FolderRepo,
    JobStore,
    NonceStore,
)
from reckon_sales_agent.storage.schema import DRIVE_SCOPE, DriveRef, JobSnapshot, TokenSet

CONNECTION, FOLDER, JOB = "Media Storage Connection", "Media Drive Folder", "Media Processing Job"
_SCOPE_SEP = " "


def _frappe():
    import frappe
    return frappe


def conf_value(key: str) -> str:
    return str(_frappe().conf.get(key) or "")


PLATFORM_SETTINGS = "Sales Agent Platform Settings"


def pick_google_client(screen: tuple[str, str], config: tuple[str, str]) -> tuple[str, str]:
    """The client typed on the settings screen when both halves are there, else the one in site config.

    The two halves are never mixed: an ID from one place with a secret from the other would not sign in.
    """
    screen, config = tuple(v.strip() for v in screen), tuple(v.strip() for v in config)
    return screen if all(screen) else config


def platform_value(field: str, secret: bool = False) -> str:
    """One value from Platform Settings. A secret is decrypted here and only ever used on the server."""
    settings = _frappe().get_cached_doc(PLATFORM_SETTINGS)
    value = settings.get(field)
    if value and secret:
        value = settings.get_password(field, raise_exception=False)
    return str(value or "").strip()


def google_value(field: str) -> str:
    """A public Google value (never the secret): the settings screen first, then site config."""
    return platform_value(field) or conf_value("rsa_" + field).strip()


def _google_pair() -> tuple[str, str]:
    return pick_google_client(
        (platform_value("google_client_id"), platform_value("google_client_secret", secret=True)),
        (conf_value("rsa_google_client_id"), conf_value("rsa_google_client_secret")))


def google_ready() -> bool:
    """Is the platform's Google app set up? Says nothing about what it is."""
    return all(_google_pair())


def google_client() -> tuple[str, str]:
    """The platform's Google OAuth client: Platform Settings, or site config on sites set up that way."""
    frappe = _frappe()
    client_id, secret = _google_pair()
    if not client_id or not secret:
        frappe.throw(frappe._("Google Drive is not set up yet. A system administrator can add the Google client ID "
                              "and secret in Sales Agent Platform Settings, under Google Drive."))
    return client_id, secret


def redirect_uri() -> str:
    from frappe.utils import get_url
    return get_url("/api/method/reckon_sales_agent.api_v1_drive.oauth_callback")


def scratch_root() -> str:
    frappe = _frappe()
    return conf_value("rsa_scratch_root") or os.path.join(tempfile.gettempdir(), "reckon_sales_agent_scratch",
                                                          frappe.local.site or "site")


def workspace_manager():
    from reckon_sales_agent.storage.workspace import (
        DEFAULT_MAX_BYTES,
        DEFAULT_RETENTION_HOURS,
        WorkspaceManager,
    )
    frappe = _frappe()
    return WorkspaceManager(scratch_root(),
                            float(frappe.conf.get("rsa_scratch_retention_hours") or DEFAULT_RETENTION_HOURS),
                            int(frappe.conf.get("rsa_scratch_max_bytes") or DEFAULT_MAX_BYTES))


def _ts(value) -> float:
    if not value:
        return 0.0
    from frappe.utils import get_datetime
    return get_datetime(value).timestamp()


def _dt(epoch: float):
    from datetime import datetime
    return datetime.fromtimestamp(epoch) if epoch else None


class FrappeConnectionRepo(ConnectionRepo):
    def get(self, company):
        frappe = _frappe()
        if not frappe.db.exists(CONNECTION, company):
            return None
        doc = frappe.get_doc(CONNECTION, company)
        access = doc.get_password("access_token", raise_exception=False) if doc.access_token else ""
        refresh = doc.get_password("refresh_token", raise_exception=False) if doc.refresh_token else ""
        tokens = TokenSet(access or "", refresh or "", _ts(doc.token_expires_at),
                          tuple((doc.granted_scopes or "").split()), doc.google_account or "") \
            if (access or refresh) else None
        return ConnectionRecord(company, doc.status, tokens, doc.root_folder_id or "", doc.root_folder_name or "")

    def _doc(self, company):
        frappe = _frappe()
        if frappe.db.exists(CONNECTION, company):
            return frappe.get_doc(CONNECTION, company)
        return frappe.get_doc({"doctype": CONNECTION, "company": company})

    def _save(self, doc):
        doc.flags.ignore_permissions = True
        doc.save()

    def save_tokens(self, company, tokens, connected_by):
        doc = self._doc(company)
        doc.update({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token,
                    "token_expires_at": _dt(tokens.expires_at), "granted_scopes": _SCOPE_SEP.join(tokens.scopes),
                    "google_account": tokens.account, "connected_by": connected_by, "revoked_on": None})
        self._save(doc)

    def update_access(self, company, tokens):
        doc = self._doc(company)
        doc.update({"access_token": tokens.access_token, "token_expires_at": _dt(tokens.expires_at)})
        if tokens.refresh_token:
            doc.refresh_token = tokens.refresh_token
        doc.last_verified = _frappe().utils.now_datetime()
        self._save(doc)

    def touch_verified(self, company):
        doc = self._doc(company)
        doc.last_verified = _frappe().utils.now_datetime()
        self._save(doc)

    def set_status(self, company, status, error=""):
        from reckon_sales_agent.storage.drive_errors import scrub
        doc = self._doc(company)
        doc.status, doc.last_error = status, scrub(error)
        doc.revoked_on = _frappe().utils.now_datetime() if status == "Revoked" else None
        self._save(doc)

    def set_root(self, company, folder_id, name):
        doc = self._doc(company)
        doc.root_folder_id, doc.root_folder_name = folder_id, name
        self._save(doc)

    def clear(self, company):
        """Disconnect: wipe tokens and root. The record stays so the history shows the Company disconnected."""
        doc = self._doc(company)
        doc.update({"access_token": "", "refresh_token": "", "token_expires_at": None, "granted_scopes": "",
                    "root_folder_id": "", "root_folder_name": "", "status": "Revoked"})
        doc.revoked_on = _frappe().utils.now_datetime()
        self._save(doc)
        from frappe.utils.password import delete_all_passwords_for
        delete_all_passwords_for(CONNECTION, company)


class FrappeFolderRepo(FolderRepo):
    def get(self, company, purpose, campaign_id):
        frappe = _frappe()
        row = frappe.db.get_value(FOLDER, {"company": company, "purpose": purpose, "campaign_id": campaign_id or ""},
                                  ["folder_id", "display_name"], as_dict=True)
        return DriveRef(row.folder_id, row.display_name or "", purpose, campaign_id) if row else None

    def save(self, company, ref, parent_id):
        frappe = _frappe()
        frappe.get_doc({"doctype": FOLDER, "company": company, "folder_id": ref.folder_id,
                        "parent_folder_id": parent_id, "purpose": ref.purpose, "campaign_id": ref.campaign_id or "",
                        "display_name": ref.name, "connection": company}).insert(ignore_permissions=True)

    def delete(self, company, folder_id):
        _frappe().db.delete(FOLDER, {"company": company, "folder_id": folder_id})

    def delete_all(self, company):
        _frappe().db.delete(FOLDER, {"company": company})

    def owns(self, company, folder_id):
        return bool(_frappe().db.exists(FOLDER, {"company": company, "folder_id": folder_id}))


class FrappeNonceStore(NonceStore):
    PREFIX = "rsa_drive_oauth:"

    def put(self, nonce, payload, ttl_seconds):
        _frappe().cache.set_value(self.PREFIX + nonce, payload, expires_in_sec=ttl_seconds)

    def pop(self, nonce):
        cache = _frappe().cache
        value = cache.get_value(self.PREFIX + nonce)
        cache.delete_value(self.PREFIX + nonce)
        return value


class FrappeJobStore(JobStore):
    FIELDS = ("company", "status", "failed_at_state", "idempotency_key", "mime_type", "expected_sha256", "temp_file",
              "output_folder_id", "output_drive_file_id", "drive_verified", "attempts", "error_code", "error_detail",
              "cleanup_status")

    def load(self, job_name):
        frappe = _frappe()
        row = frappe.db.get_value(JOB, job_name, list(self.FIELDS), as_dict=True)
        if not row:
            return None
        return JobSnapshot(name=job_name, company=row.company, status=row.status, failed_at_state=row.failed_at_state or None,
                           idempotency_key=row.idempotency_key or "", mime_type=row.mime_type or "",
                           expected_sha256=row.expected_sha256 or "", temp_file=row.temp_file or "",
                           folder_id=row.output_folder_id or "", output_drive_file_id=row.output_drive_file_id or "",
                           drive_verified=bool(row.drive_verified), attempts=row.attempts or 0,
                           error_code=row.error_code or "",
                           extra={"error_detail": row.error_detail or "", "cleanup_status": row.cleanup_status or "Pending"})

    def save(self, job):
        frappe = _frappe()
        frappe.db.set_value(JOB, job.name, {
            "status": job.status, "failed_at_state": job.failed_at_state or "", "output_drive_file_id": job.output_drive_file_id,
            "drive_verified": 1 if job.drive_verified else 0, "attempts": job.attempts, "error_code": job.error_code,
            "error_detail": job.extra.get("error_detail", ""), "cleanup_status": job.extra.get("cleanup_status", "Pending")})
        frappe.db.commit()      # persist the state before the next stage: a crash must resume from here

    def mark_cleanup(self, job_name, status):
        _frappe().db.set_value(JOB, job_name, "cleanup_status", status)


def build_service():
    """A DriveStorageService wired to Frappe storage and the platform's Google client."""
    from reckon_sales_agent.storage import drive_client
    from reckon_sales_agent.storage.credentials import CredentialManager
    from reckon_sales_agent.storage.service import DriveStorageService

    client_id, secret = google_client()
    connections = FrappeConnectionRepo()
    credentials = CredentialManager(connections, lambda tokens: drive_client.refresh(tokens, client_id, secret))
    return DriveStorageService(connections, FrappeFolderRepo(), credentials,
                               lambda tokens: drive_client.build_api(tokens, client_id, secret))


def build_oauth():
    from frappe.utils.password import get_encryption_key

    from reckon_sales_agent.storage import drive_client
    from reckon_sales_agent.storage.drive_oauth import DriveOAuth

    client_id, secret = google_client()
    uri = redirect_uri()

    def account_lookup(tokens):
        return drive_client.build_api(tokens, client_id, secret).about_user()

    return DriveOAuth(
        FrappeConnectionRepo(), FrappeNonceStore(), get_encryption_key(),
        authorization_url=lambda state, code_verifier: drive_client.authorization_url(client_id, secret, uri, state, code_verifier),
        exchange_code=lambda code, code_verifier: drive_client.exchange_code(client_id, secret, uri, code, code_verifier),
        account_lookup=account_lookup, folders=FrappeFolderRepo())


__all__ = ["build_service", "build_oauth", "workspace_manager", "FrappeJobStore", "DRIVE_SCOPE"]
