"""Frappe implementations of the Canva ports. Imports Frappe: not loaded by the unit tests.

All database access happens on the calling thread. Every read filters by Company; system writes use
``ignore_permissions`` only after the service resolved and checked the Company. Tokens live in encrypted Password
fields (permlevel 1) and are never returned.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime

import frappe

from reckon_sales_agent.contracts.canva import CanvaSettings
from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.canva.credentials import CanvaCredentials
from reckon_sales_agent.media.canva.deps import CanvaDeps
from reckon_sales_agent.media.canva.oauth import CanvaOAuth
from reckon_sales_agent.media.canva.ports import CanvaConnectionRepo, CanvaRecord, DesignRepo
from reckon_sales_agent.media.canva.service import CanvaServiceImpl
from reckon_sales_agent.media.frappe_ports import FrappeMediaChecks, FrappeMediaRepo, LazyStorage
from reckon_sales_agent.storage.frappe_adapters import FrappeNonceStore, workspace_manager
from reckon_sales_agent.storage.schema import TokenSet

CONNECTION, DESIGN = "Canva Connection", "Canva Design"
_SEP = " "
DESIGN_FIELDS = ("campaign", "exported_drive_file_id", "source_asset", "source_revision", "canva_design_id", "status", "last_export_job", "exported_revision",
                 "created_by", "export_format", "export_requested_by", "export_started_at", "last_error")


def _ts(value) -> float:
    if not value:
        return 0.0
    from frappe.utils import get_datetime
    return get_datetime(value).timestamp()


def _dt(epoch: float):
    return datetime.fromtimestamp(epoch) if epoch else None


class FrappeCanvaConnectionRepo(CanvaConnectionRepo):
    def get(self, company):
        if not frappe.db.exists(CONNECTION, company):
            return None
        doc = frappe.get_doc(CONNECTION, company)
        access = doc.get_password("access_token", raise_exception=False) if doc.access_token else ""
        refresh = doc.get_password("refresh_token", raise_exception=False) if doc.refresh_token else ""
        tokens = TokenSet(access or "", refresh or "", _ts(doc.token_expires_at), tuple((doc.granted_scopes or "").split()),
                          doc.account_label or "") if (access or refresh) else None
        return CanvaRecord(company, doc.state, doc.account_label or "", tokens)

    def _doc(self, company):
        if frappe.db.exists(CONNECTION, company):
            return frappe.get_doc(CONNECTION, company)
        return frappe.get_doc({"doctype": CONNECTION, "company": company})

    @staticmethod
    def _save(doc):
        doc.flags.ignore_permissions = True
        doc.save()

    def save_tokens(self, company, tokens, connected_by, account_label):
        doc = self._doc(company)
        doc.update({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token,
                    "token_expires_at": _dt(tokens.expires_at), "granted_scopes": _SEP.join(tokens.scopes),
                    "account_label": account_label, "connected_by": connected_by, "state": "connected",
                    "last_error": ""})
        self._save(doc)

    def update_tokens(self, company, tokens):
        doc = self._doc(company)
        doc.update({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token,
                    "token_expires_at": _dt(tokens.expires_at), "granted_scopes": _SEP.join(tokens.scopes),
                    "last_error": ""})
        self._save(doc)

    def set_state(self, company, state, error=""):
        doc = self._doc(company)
        doc.state, doc.last_error = state, (error or "")[:300]
        self._save(doc)

    def clear(self, company):
        if not frappe.db.exists(CONNECTION, company):
            return
        doc = self._doc(company)
        doc.update({"access_token": "", "refresh_token": "", "token_expires_at": None, "granted_scopes": "",
                    "state": "not_connected", "account_label": "", "last_error": ""})
        self._save(doc)
        from frappe.utils.password import delete_all_passwords_for
        delete_all_passwords_for(CONNECTION, company)

    @contextmanager
    def locked(self, company):
        """Row lock on the connection until the next commit. The lock exists only when the row exists."""
        frappe.db.sql("select name from `tabCanva Connection` where name = %s for update", (company,))
        yield

    def commit(self):
        frappe.db.commit()


class FrappeDesignRepo(DesignRepo):
    def create(self, fields):
        doc = frappe.get_doc({"doctype": DESIGN, **fields})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get(self, name):
        return frappe.db.get_value(DESIGN, name, "*", as_dict=True) if name and frappe.db.exists(DESIGN, name) else None

    def update(self, name, **fields):
        unknown = set(fields) - set(DESIGN_FIELDS)
        if unknown:
            raise ValidationFailed("This design cannot be updated.", f"unknown design fields {sorted(unknown)}")
        doc = frappe.get_doc(DESIGN, name)
        doc.update(fields)
        doc.flags.ignore_permissions = True
        doc.save()

    def find_recent(self, company, asset, revision, user, since_epoch):
        rows = frappe.get_all(DESIGN, filters={"company": company, "source_asset": asset, "source_revision": revision,
                                               "created_by": user, "creation": [">=", _dt(since_epoch)]},
                              fields=["*"], order_by="creation desc", limit_page_length=1)
        return dict(rows[0]) if rows else None

    def list(self, company, asset, limit):
        filters = {"company": company, **({"source_asset": asset} if asset else {})}
        return [dict(r) for r in frappe.get_all(DESIGN, filters=filters, fields=["*"], order_by="creation desc",
                                                limit_page_length=limit)]

    def stale_exporting(self, older_than_epoch):
        return [dict(r) for r in frappe.get_all(DESIGN, filters={"status": "exporting", "modified": ["<", _dt(older_than_epoch)]},
                                                fields=["*"], limit_page_length=100)]


def enqueue(design: str, kind: str) -> None:
    frappe.enqueue("reckon_sales_agent.media.canva.service.run_canva_export", queue="long", timeout=900,
                   enqueue_after_commit=True, job_id=f"rsa-canva-{design}-{kind}", deduplicate=True, design=design, kind=kind)


def conf_value(key: str) -> str:
    return str(frappe.conf.get(key) or "")


def canva_client_credentials() -> tuple[str, str]:
    settings = CanvaSettings()
    client_id, secret = conf_value(settings.client_id_key), conf_value(settings.client_secret_key)
    if not client_id or not secret:
        frappe.throw(frappe._("Canva is not set up on this site yet. Ask the system administrator."))
    return client_id, secret


def redirect_uri() -> str:
    from frappe.utils import get_url
    return get_url("/api/method/reckon_sales_agent.api_v1_canva.oauth_callback")


def build() -> CanvaServiceImpl:
    from frappe.utils.password import get_encryption_key

    from reckon_sales_agent.media.canva.credentials import REQUIRED_SCOPES
    from reckon_sales_agent.providers.canva import CanvaAuth, build_client
    from reckon_sales_agent.providers.canva_fake import FakeCanvaAuth, FakeCanvaClient

    settings = CanvaSettings()
    if frappe.conf.get("rsa_media_allow_fake") and not conf_value(settings.client_id_key):
        client, auth = FakeCanvaClient(lenient=True), FakeCanvaAuth(REQUIRED_SCOPES, redirect_uri=redirect_uri())
    else:
        client_id, secret = canva_client_credentials()
        client, auth = build_client(conf_value, settings), CanvaAuth(client_id, secret, redirect_uri(), REQUIRED_SCOPES)
    repo = FrappeCanvaConnectionRepo()
    credentials = CanvaCredentials(repo, auth.refresh)
    deps = CanvaDeps(FrappeMediaRepo(), FrappeMediaChecks(), LazyStorage(), workspace_manager(), credentials, client,
                     FrappeDesignRepo(), enqueue, settings)
    oauth = CanvaOAuth(repo, FrappeNonceStore(), get_encryption_key(), authorization_url=auth.authorization_url,
                       exchange_code=auth.exchange_code, revoke=auth.revoke, account_label=client.account_label)
    return CanvaServiceImpl(deps, oauth)
