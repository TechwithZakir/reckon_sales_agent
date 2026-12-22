"""Frappe implementations of the media ports. Imports Frappe: not loaded by the unit tests of the core.

All database access happens on the calling thread (the request or the RQ worker that owns the connection). Every
read filters by Company; system writes use ``ignore_permissions`` only after the service resolved and checked the
Company. No media bytes pass through here: rows hold metadata and Drive file IDs only.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime

import frappe

from reckon_sales_agent.constants import (
    ADMIN_ROLE,
    APPROVER_ROLES,
    MANAGER_ROLE,
    USER_ROLE,
    VENDOR_ROLES,
)
from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media import budget as bud
from reckon_sales_agent.media.service import MediaSettings, MediaStudioService
from reckon_sales_agent.media.skills import SkillRegistry
from reckon_sales_agent.storage.frappe_adapters import FrappeJobStore, workspace_manager

JOB, ASSET, REVISION = "Media Generation Job", "Media Asset", "Media Asset Revision"
USAGE, APPROVAL, PROCESSING = "Media Generation Usage", "Media Approval", "Media Processing Job"
BRAND, REGISTRY = "Brand Profile", "Model Registry"
PROCESSING_FIELDS = ("output_folder_id", "temp_file", "mime_type", "expected_sha256")


def _save(doc) -> None:
    doc.flags.ignore_permissions = True
    doc.save()                      # runs the DocType guards: status transitions, Company links, approval rules


class FrappeMediaRepo:
    # -- configuration ---------------------------------------------------------------------------------------
    def brand(self, company):
        return frappe.db.get_value(BRAND, company, "*", as_dict=True) if frappe.db.exists(BRAND, company) else None

    def registry_rows(self):
        return [dict(r) for r in frappe.get_all(REGISTRY, fields=["*"])]

    # -- generation jobs -------------------------------------------------------------------------------------
    def create_job(self, fields):
        doc = frappe.get_doc({"doctype": JOB, **fields})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get_job(self, name):
        return frappe.db.get_value(JOB, name, "*", as_dict=True) if frappe.db.exists(JOB, name) else None

    def update_job(self, name, **fields):
        doc = frappe.get_doc(JOB, name)
        doc.update(fields)
        _save(doc)

    def find_job_by_key(self, company, key):
        return frappe.db.get_value(JOB, {"company": company, "idempotency_key": key, "parent_job": ""}, "name")

    def list_jobs(self, company, limit):
        return [dict(r) for r in frappe.get_all(JOB, filters={"company": company, "parent_job": ""}, fields=["*"],
                                                order_by="creation desc", limit_page_length=limit)]

    def children(self, parent):
        return [dict(r) for r in frappe.get_all(JOB, filters={"parent_job": parent}, fields=["*"], order_by="slide_no asc")]

    def find_job_by_processing(self, processing_job):
        return frappe.db.get_value(JOB, {"processing_job": processing_job}, "name")

    def stale_jobs(self, statuses, older_than_epoch):
        cutoff = datetime.fromtimestamp(older_than_epoch)
        return [dict(r) for r in frappe.get_all(
            JOB, filters={"status": ["in", list(statuses)], "modified": ["<", cutoff]}, fields=["*"], limit_page_length=100)]

    # -- storage job paired with a generation job ------------------------------------------------------------
    def create_processing_job(self, company, idempotency_key):
        values = {"doctype": PROCESSING, "company": company, "operation": "Other", "status": "QUEUED",
                  "idempotency_key": idempotency_key}
        if frappe.db.exists("Media Storage Connection", company):
            values["connection"] = company
        doc = frappe.get_doc(values)
        doc.insert(ignore_permissions=True)
        return doc.name

    def processing_store(self):
        return FrappeJobStore()

    def set_processing_fields(self, name, **fields):
        unknown = set(fields) - set(PROCESSING_FIELDS)
        if unknown:
            raise ValidationFailed("This job cannot be updated.", f"unknown processing fields {sorted(unknown)}")
        frappe.db.set_value(PROCESSING, name, fields)

    # -- assets and revisions --------------------------------------------------------------------------------
    def create_asset(self, fields):
        doc = frappe.get_doc({"doctype": ASSET, **fields})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get_asset(self, name):
        return frappe.db.get_value(ASSET, name, "*", as_dict=True) if frappe.db.exists(ASSET, name) else None

    def update_asset(self, name, **fields):
        doc = frappe.get_doc(ASSET, name)
        doc.update(fields)
        _save(doc)

    def list_assets(self, company, campaign, approval_status, limit):
        filters = {"company": company}
        if campaign:
            filters["campaign"] = campaign
        if approval_status:
            filters["approval_status"] = approval_status
        return [dict(r) for r in frappe.get_all(ASSET, filters=filters, fields=["*"], order_by="creation desc",
                                                limit_page_length=limit)]

    def create_revision(self, fields):
        frappe.get_doc({"doctype": REVISION, **fields}).insert(ignore_permissions=True)

    @staticmethod
    def _revision_name(asset, revision):
        return f"{asset}-R{int(revision):03d}"

    def get_revision(self, asset, revision):
        name = self._revision_name(asset, revision)
        return frappe.db.get_value(REVISION, name, "*", as_dict=True) if frappe.db.exists(REVISION, name) else None

    def revisions(self, asset):
        return [dict(r) for r in frappe.get_all(REVISION, filters={"asset": asset}, fields=["*"], order_by="revision asc")]

    def next_revision(self, asset):
        rows = frappe.get_all(REVISION, filters={"asset": asset}, pluck="revision")
        return (max(rows) if rows else 0) + 1

    def update_revision(self, asset, revision, **fields):
        doc = frappe.get_doc(REVISION, self._revision_name(asset, revision))
        doc.update(fields)
        _save(doc)

    def known_phashes(self, company):
        return {h for h in frappe.get_all(REVISION, filters={"company": company}, pluck="perceptual_hash") if h}

    def find_asset_by_drive_file(self, company, drive_file_id):
        name = frappe.db.get_value(ASSET, {"company": company, "drive_file_id": drive_file_id}, "name")
        return self.get_asset(name) if name else None

    def known_hashes(self, company):
        return {h for h in frappe.get_all(REVISION, filters={"company": company}, pluck="checksum_sha256") if h}

    # -- approvals (append-only) -----------------------------------------------------------------------------
    def add_approval(self, fields):
        try:
            frappe.get_doc({"doctype": APPROVAL, **fields}).insert(ignore_permissions=True)
        except frappe.DuplicateEntryError:
            raise ValidationFailed("A decision was already made for this version.", "duplicate approval") from None

    def get_approval(self, asset, revision):
        name = f"{asset}-R{int(revision):03d}-D"
        return frappe.db.get_value(APPROVAL, name, "*", as_dict=True) if frappe.db.exists(APPROVAL, name) else None

    def commit(self):
        frappe.db.commit()

    def rollback(self):
        frappe.db.rollback()


class FrappeBudgetStore:
    """Media Generation Usage rows are the ledger. ``lock`` takes a row lock on the Company until the transaction ends,
    so two requests of the same Company cannot both pass the same remaining budget."""

    @contextmanager
    def lock(self, company):
        frappe.db.sql("select name from `tabCompany` where name = %s for update", (company,))
        yield

    @staticmethod
    def _row(r) -> bud.UsageRow:
        return bud.UsageRow(name=r["name"], company=r["company"], job=r["job"], period=r["period"],
                            provider=r.get("provider") or "", model=r.get("model") or "",
                            estimated_cost=float(r.get("estimated_cost") or 0), actual_cost=float(r.get("actual_cost") or 0),
                            status=r["status"], quantity=float(r.get("quantity") or 1), unit=r.get("unit") or "image",
                            currency=r.get("currency") or "USD", category=r.get("category") or "image",
                            row_type=r.get("row_type") or "Usage", resolution=r.get("resolution") or "",
                            input_tokens=int(r.get("input_tokens") or 0), output_tokens=int(r.get("output_tokens") or 0),
                            latency_ms=int(r.get("latency_ms") or 0), response_meta=r.get("response_meta") or "",
                            effort=r.get("effort") or "", cache_read_tokens=int(r.get("cache_read_tokens") or 0),
                            cache_write_tokens=int(r.get("cache_write_tokens") or 0))

    def rows(self, company, period):
        """Spend rows only. Metric rows (latency, fallbacks, errors) are read through ``metric_rows``."""
        return [self._row(r) for r in frappe.get_all(
            USAGE, filters={"company": company, "period": period, "row_type": ["!=", "Metric"]}, fields=["*"])]

    def metric_rows(self, company, period):
        return [self._row(r) for r in frappe.get_all(
            USAGE, filters={"company": company, "period": period, "row_type": "Metric"}, fields=["*"],
            limit_page_length=5000)]

    def add(self, row):
        doc = frappe.get_doc({"doctype": USAGE, "company": row.company, "job": row.job, "period": row.period,
                              "status": row.status, "provider": row.provider, "model": row.model,
                              "category": row.category, "row_type": row.row_type, "quantity": row.quantity,
                              "unit": row.unit, "estimated_cost": row.estimated_cost, "actual_cost": row.actual_cost,
                              "currency": row.currency, "resolution": row.resolution,
                              "input_tokens": row.input_tokens, "output_tokens": row.output_tokens,
                              "latency_ms": row.latency_ms, "response_meta": row.response_meta,
                              "effort": row.effort, "cache_read_tokens": row.cache_read_tokens,
                              "cache_write_tokens": row.cache_write_tokens,
                              "recorded_at": frappe.utils.now_datetime()})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get(self, name):
        if not name or not frappe.db.exists(USAGE, name):
            return None
        return self._row(frappe.db.get_value(USAGE, name, "*", as_dict=True))

    def update(self, name, **fields):
        doc = frappe.get_doc(USAGE, name)
        doc.update(fields)
        if fields.get("status") == bud.RECONCILED:
            doc.reconciled_on = frappe.utils.now_datetime()
        _save(doc)


class FrappeMediaChecks:
    VIEW_ROLES = frozenset({ADMIN_ROLE, MANAGER_ROLE, USER_ROLE, *VENDOR_ROLES})

    def company_active(self, company):
        return bool(frappe.db.exists("Company", company))

    def entitled(self, company):
        from reckon_sales_agent.usage import NotEntitled, assert_entitled

        try:
            assert_entitled(company)
        except NotEntitled:
            return False
        return True

    def user_can(self, company, user, action):
        from reckon_sales_agent.crm_tenancy import get_tenant_company

        if user == "Administrator":
            return True
        if not frappe.db.get_value("User", user, "enabled"):
            return False
        roles = set(frappe.get_roles(user))
        wanted = set(APPROVER_ROLES) if action == "approve" else set(self.VIEW_ROLES)
        if not roles & wanted:
            return False
        if roles & set(VENDOR_ROLES):                 # platform staff act across Companies
            return True
        return get_tenant_company(user) == company


class LazyStorage:
    """Builds the Drive service on first use, so generation with no Drive needs does not require Drive setup."""

    def __init__(self):
        self._service = None

    def __getattr__(self, name):
        if self._service is None:
            from reckon_sales_agent.storage.frappe_adapters import build_service

            self._service = build_service()
        return getattr(self._service, name)


def enqueue(media_job: str, kind: str) -> None:
    frappe.enqueue("reckon_sales_agent.media.service.run_media_job", queue="long", timeout=900,
                   enqueue_after_commit=True, job_id=f"rsa-media-{media_job}-{kind}", deduplicate=True,
                   media_job=media_job, kind=kind)


def _log_error(title: str, exc: Exception) -> None:
    frappe.log_error(title=title, message=type(exc).__name__)       # class name only: never the SDK message


def _reserve_ai(company: str) -> bool:
    """Count one AI call in the Company's monthly AI plan (the same quota the research and content agents use).
    False when the limit is used up, so the skill uses its standard rules instead."""
    from reckon_sales_agent.constants import USAGE_AI
    from reckon_sales_agent.usage import QuotaExceeded, remaining, reserve

    if remaining(company, USAGE_AI) <= 0:
        return False
    try:
        reserve(company, USAGE_AI, 1)
    except QuotaExceeded:
        return False
    return True


def _llm_for(allow_fake: bool):
    """The Company's AI (``providers.factory.get_llm``: honours the platform and Company AI switches, key, pause on a
    billing problem). With no AI set up, a sandbox that allows fake providers gets the offline fake LLM."""
    def pick(company: str):
        from reckon_sales_agent.providers.factory import get_llm

        llm = get_llm(company, "media")
        if llm is None and allow_fake:
            from reckon_sales_agent.media.fake_llm import FakeLLM

            return FakeLLM()
        return llm
    return pick


def _runlog_for(company: str, run_doctype: str, run_name: str, user: str):
    from reckon_sales_agent.media import runlog_frappe

    return runlog_frappe.recorder_for(company, run_doctype, run_name, user)


def _notify_finished(run_doctype: str, run_name: str) -> None:
    from reckon_sales_agent.media import run_alerts

    run_alerts.queue_alert(run_doctype, run_name)


def _provider_ready(entry, company: str, language: str) -> bool:
    """Can this image service work for this Company right now? Keys are only checked for presence, never read out."""
    provider = entry.spec.provider
    if provider == "anthropic":
        from reckon_sales_agent.providers.factory import get_llm
        from reckon_sales_agent.providers.media.render_svg import bangla_font_available

        if get_llm(company, "media") is None:
            return False
        return language != "Bangla" or bangla_font_available()
    if provider == "openai":
        from reckon_sales_agent.providers.media.image_openai import CONFIG_KEY
    elif provider == "gemini":
        from reckon_sales_agent.providers.media.image_gemini import CONFIG_KEY
    else:
        return True
    from reckon_sales_agent.providers.media.keys import frappe_conf_get

    return bool(frappe_conf_get()(CONFIG_KEY))


def build() -> MediaStudioService:
    from reckon_sales_agent.providers.media.factory import build_image_provider
    from reckon_sales_agent.providers.media.keys import frappe_conf_get

    conf = frappe.conf
    settings = MediaSettings(
        default_monthly_budget=float(conf.get("rsa_media_monthly_budget") or bud.DEFAULT_MONTHLY_BUDGET),
        allow_fake=bool(conf.get("rsa_media_allow_fake")),
        recommended_side=int(conf.get("rsa_media_recommended_side") or 1024))
    return MediaStudioService(
        FrappeMediaRepo(), FrappeMediaChecks(), FrappeBudgetStore(), LazyStorage(), workspace_manager(),
        lambda entry: build_image_provider(entry, frappe_conf_get()), SkillRegistry(),
        enqueue, settings=settings, log_error=_log_error, llm_for=_llm_for(settings.allow_fake),
        ai_quota=_reserve_ai, runlog_for=_runlog_for, notify_finished=_notify_finished,
        provider_ready=_provider_ready)
