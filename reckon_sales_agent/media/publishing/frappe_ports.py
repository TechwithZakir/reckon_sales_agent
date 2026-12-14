"""Frappe implementations of the publishing ports. Imports Frappe: not loaded by the unit tests.

All database access happens on the calling thread. Every read filters by Company. Access tokens of social accounts
stay in the encrypted Password field and are handed only to the channel object built for one publish call.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime

import frappe

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.frappe_ports import FrappeMediaChecks, FrappeMediaRepo, LazyStorage
from reckon_sales_agent.media.publishing import states as st
from reckon_sales_agent.media.publishing.channels import FakeChannel, SocialClientChannel
from reckon_sales_agent.media.publishing.ports import PublicationRepo
from reckon_sales_agent.media.publishing.service import PublishingService
from reckon_sales_agent.storage.frappe_adapters import workspace_manager

PUBLICATION, ACCOUNT = "Media Publication", "Sales Social Account"
FIELDS = ("status", "scheduled_for", "error", "outcome_unknown", "attempts", "approved_by", "approved_on",
          "approval_fingerprint", "revision_approved_by", "revision_approved_on", "external_id", "external_url",
          "published_on", "last_attempt_at")
_TIME_FIELDS = ("scheduled_for", "approved_on", "revision_approved_on", "published_on", "last_attempt_at")


def _ts(value) -> float:
    if not value:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    from frappe.utils import get_datetime

    return get_datetime(value).timestamp()


def _dt(epoch):
    return datetime.fromtimestamp(float(epoch)) if epoch else None


def _row(doc_dict) -> dict:
    row = dict(doc_dict)
    for key in _TIME_FIELDS + ("modified", "creation"):
        if key in row:
            row[key] = _ts(row[key])
    return row


class FrappePublicationRepo(PublicationRepo):
    def create(self, fields):
        values = {k: (_dt(v) if k in _TIME_FIELDS else v) for k, v in fields.items()}
        doc = frappe.get_doc({"doctype": PUBLICATION, **values})
        doc.insert(ignore_permissions=True)
        return doc.name

    def get(self, name):
        if not name or not frappe.db.exists(PUBLICATION, name):
            return None
        return _row(frappe.db.get_value(PUBLICATION, name, "*", as_dict=True))

    def update(self, name, **fields):
        unknown = set(fields) - set(FIELDS)
        if unknown:
            raise ValidationFailed("This post cannot be updated.", f"unknown publication fields {sorted(unknown)}")
        doc = frappe.get_doc(PUBLICATION, name)
        doc.update({k: (_dt(v) if k in _TIME_FIELDS else v) for k, v in fields.items()})
        doc.flags.ignore_permissions = True
        doc.save()

    def find_active_by_key(self, company, key):
        rows = frappe.get_all(PUBLICATION, filters={"company": company, "idempotency_key": key,
                                                    "status": ["in", sorted(st.ACTIVE)]},
                              fields=["*"], order_by="creation desc", limit_page_length=1)
        return _row(rows[0]) if rows else None

    def claim(self, name, from_statuses, now):
        """Row lock, then check and change: only the worker that sees an allowed status proceeds."""
        row = frappe.db.get_value(PUBLICATION, name, ["status", "attempts"], as_dict=True, for_update=True)
        if not row or row.status not in from_statuses:
            return False
        frappe.db.set_value(PUBLICATION, name, {"status": "publishing", "attempts": int(row.attempts or 0) + 1,
                                                "last_attempt_at": _dt(now)})
        return True

    def list(self, company, status, asset, limit):
        filters = {"company": company, **({"status": status} if status else {}), **({"asset": asset} if asset else {})}
        return [_row(r) for r in frappe.get_all(PUBLICATION, filters=filters, fields=["*"], order_by="creation desc",
                                                limit_page_length=limit)]

    def due(self, now, limit):
        return [_row(r) for r in frappe.get_all(PUBLICATION, filters={"status": "scheduled", "scheduled_for": ["<=", _dt(now)]},
                                                fields=["name", "company"], limit_page_length=limit)]

    def stale_publishing(self, older_than_epoch):
        return [_row(r) for r in frappe.get_all(PUBLICATION, filters={"status": "publishing",
                                                                      "modified": ["<", _dt(older_than_epoch)]},
                                                fields=["name", "company"], limit_page_length=100)]

    def count_since(self, company, channel, since_epoch):
        return frappe.db.count(PUBLICATION, {"company": company, "channel": channel, "status": ["in", ["publishing", "published"]],
                                             "last_attempt_at": [">=", _dt(since_epoch)]})

    def rows_for_metrics(self, company):
        filters = {"company": company} if company else {}
        return [_row(r) for r in frappe.get_all(PUBLICATION, filters=filters, fields=["name", "status", "scheduled_for",
                                                                                      "modified", "creation"],
                                                limit_page_length=0)]

    @contextmanager
    def locked(self, key):
        with frappe.cache().lock(f"rsa-publication-create:{key}", timeout=30):
            yield

    def commit(self):
        frappe.db.commit()

    def rollback(self):
        frappe.db.rollback()


class FrappePublishPolicy:
    def kill_switch(self, company):
        from reckon_sales_agent.usage import get_settings

        return bool(get_settings(company).kill_switch)

    def publishing_enabled(self, company):
        from reckon_sales_agent.usage import platform_settings

        return bool(platform_settings().get("social_enabled"))

    def daily_limit(self, company, channel):
        try:
            return max(1, int(frappe.conf.get("rsa_publish_daily_limit") or st.DEFAULT_DAILY_LIMIT))
        except (TypeError, ValueError):
            return st.DEFAULT_DAILY_LIMIT


class FrappeChannelFactory:
    """The Company's own Sales Social Accounts. ``Fake (test only)`` exists only when ``rsa_publish_allow_fake`` is set."""

    def __init__(self, allow_fake: bool):
        self.allow_fake = allow_fake
        self._fake = FakeChannel()

    def account_ok(self, company, channel, account):
        if channel == st.FAKE_CHANNEL:
            return self.allow_fake
        row = frappe.db.get_value(ACCOUNT, account, ["company", "platform", "enabled"], as_dict=True) if account else None
        return bool(row and row.company == company and row.platform == channel and row.enabled)

    def channel_for(self, company, channel, account):
        if channel == st.FAKE_CHANNEL:
            if not self.allow_fake:
                raise ValidationFailed("Test posting is not switched on.", "fake channel off")
            return self._fake
        if not self.account_ok(company, channel, account):
            raise ValidationFailed("The account for this post is not connected any more.", "account not usable")
        from reckon_sales_agent.agents.social import client_for
        from reckon_sales_agent.usage import platform_settings

        doc = frappe.get_doc(ACCOUNT, account)
        settings = platform_settings()
        client = client_for(doc.platform, doc.account_id, doc.get_password("access_token", raise_exception=False) or "",
                            meta_version=settings.get("meta_graph_version") or "v23.0",
                            linkedin_version=settings.get("linkedin_api_version") or "202509")
        return SocialClientChannel(doc.platform, client)


def enqueue(publication: str, delay: float = 0.0) -> None:
    frappe.enqueue("reckon_sales_agent.media.publishing.service.run_publication", queue="default", timeout=600,
                   enqueue_after_commit=True, job_id=f"rsa-publish-{publication}", deduplicate=True,
                   publication=publication)


def build() -> PublishingService:
    allow_fake = bool(frappe.conf.get("rsa_publish_allow_fake"))
    media = FrappeMediaRepo()
    return PublishingService(FrappePublicationRepo(), media, FrappeMediaChecks(), LazyStorage(), workspace_manager(),
                             FrappeChannelFactory(allow_fake), FrappePublishPolicy(), enqueue, allow_fake=allow_fake,
                             log_error=lambda title, exc: frappe.log_error(title=title))
