"""Frappe side of the media autopilot: settings and items, the per-Company lock, and the scheduled jobs.

Imports Frappe: not loaded by the pure unit tests. Every read filters by Company; the Company of a job is taken from the
saved setting by the scheduler, never from a browser.
"""

from __future__ import annotations

from contextlib import contextmanager

import frappe

from reckon_sales_agent.media.autopilot import AutopilotService
from reckon_sales_agent.media.autopilot_rules import OPEN_STATUSES
from reckon_sales_agent.media.publishing.frappe_ports import _dt, _ts

SETTING, ITEM = "Media Autopilot Setting", "Media Autopilot Item"
_SETTING_TIMES = ("enabled_on", "auto_approve_on")
_ITEM_TIMES = ("scheduled_for",)
_SYSTEM_FLAGS = {"ignore_permissions": True}


def _out(values: dict, times: tuple[str, ...]) -> dict:
    row = dict(values)
    for key in times:
        row[key] = _ts(row.get(key)) or None
    if row.get("day"):
        row["day"] = str(row["day"])
    return row


def _in(values: dict, times: tuple[str, ...]) -> dict:
    return {k: (_dt(v) if k in times else v) for k, v in values.items()}


def _save(doc) -> None:
    doc.flags.update(_SYSTEM_FLAGS)
    doc.save()


class FrappeAutopilotStore:
    def get_setting(self, company):
        if not frappe.db.exists(SETTING, company):
            return None
        doc = frappe.get_doc(SETTING, company)
        row = _out(doc.as_dict(), _SETTING_TIMES)
        row["topics"] = [{"brief": t.brief, "caption": t.caption} for t in doc.topics]
        return row

    def save_setting(self, company, fields):
        exists = frappe.db.exists(SETTING, company)
        doc = frappe.get_doc(SETTING, company) if exists else frappe.get_doc({"doctype": SETTING, "company": company})
        doc.update(_in(fields, _SETTING_TIMES))
        doc.flags.update(_SYSTEM_FLAGS)
        if exists:
            doc.save()
        else:
            doc.insert()

    def get_item(self, name):
        if not frappe.db.exists(ITEM, name):
            return None
        return _out(frappe.db.get_value(ITEM, name, "*", as_dict=True), _ITEM_TIMES)

    def create_item(self, fields):
        frappe.get_doc({"doctype": ITEM, **_in(fields, _ITEM_TIMES)}).insert(ignore_permissions=True)

    def update_item(self, name, **fields):
        doc = frappe.get_doc(ITEM, name)
        doc.update(fields)
        _save(doc)

    def open_items(self, company):
        rows = frappe.get_all(ITEM, filters={"company": company, "status": ["in", list(OPEN_STATUSES)]}, fields=["*"],
                              order_by="scheduled_for asc", limit_page_length=50)
        return [_out(r, _ITEM_TIMES) for r in rows]

    def list_items(self, company, limit):
        rows = frappe.get_all(ITEM, filters={"company": company}, fields=["*"], order_by="scheduled_for desc",
                              limit_page_length=limit)
        return [_out(r, _ITEM_TIMES) for r in rows]

    @contextmanager
    def lock(self, company, wait):
        lock = frappe.cache().lock(f"{frappe.local.site}:rsa-autopilot:{company}", timeout=1800)
        held = lock.acquire(blocking=wait > 0, blocking_timeout=wait or None)
        try:
            yield held
        finally:
            if held:
                try:
                    lock.release()
                except Exception:  # noqa: BLE001 - it expired on its own
                    pass

    def commit(self):
        frappe.db.commit()

    def rollback(self):
        frappe.db.rollback()


def build() -> AutopilotService:
    from reckon_sales_agent.media.publishing.service import build_publishing_service
    from reckon_sales_agent.media.service import build_media_service

    return AutopilotService(FrappeAutopilotStore(), build_media_service(), build_publishing_service(),
                            log_error=lambda title, exc: frappe.log_error(title=title, message=type(exc).__name__))


def run_all() -> None:
    """Scheduler (every ten minutes): one background job for each Company that has autopilot on."""
    for company in frappe.get_all(SETTING, filters={"enabled": 1}, pluck="company"):
        frappe.enqueue("reckon_sales_agent.media.autopilot_frappe.run_company", queue="long", timeout=1500,
                       job_id=f"rsa-autopilot-{company}", deduplicate=True, company=company)


def run_company(company: str) -> None:
    """RQ job. The service re-checks the setting, the subscription, the person's permission and the budget."""
    build().run(company)
