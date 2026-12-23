"""Background job entry points: idempotent enqueueing and scheduled maintenance."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from reckon_sales_agent.usage import get_settings, log_activity

RESEARCH_BATCH = 10
EXPIRED_NAME = "Expired source record"


def _enqueue_job(discovery_job: str) -> None:
    # Pass the job as ``discovery_job``: frappe.enqueue consumes ``job_name`` itself.
    frappe.enqueue(
        "reckon_sales_agent.discovery.runner.run_discovery_job",
        queue="long",
        timeout=3600,
        job_id=f"sales_agent_discovery_{discovery_job}",
        deduplicate=True,
        enqueue_after_commit=True,
        discovery_job=discovery_job,
    )


def enqueue_discovery(campaign) -> str:
    """Start (or return the already running) discovery job for a campaign."""
    existing = frappe.db.get_value("Sales Discovery Job", {"discovery_campaign": campaign.name,
                                                           "status": ["in", ["Queued", "Running"]]})
    if existing:
        return existing
    settings = get_settings(campaign.company)
    active = frappe.get_all("Sales Discovery Job", filters={"company": campaign.company,
                                                            "status": ["in", ["Queued", "Running"]]}, pluck="name")
    if len(active) >= (settings.max_concurrent_jobs or 1):
        frappe.throw(_("Your plan runs {0} discovery job(s) at a time, and {1} is still running. "
                       "Wait for it to finish, or open it and cancel it.").format(
                           settings.max_concurrent_jobs or 1, ", ".join(active)),
                     title=_("A discovery job is already running"))
    if not campaign.planned_queries:
        frappe.throw(_("Preview the planned searches first."))
    job = frappe.get_doc({
        "doctype": "Sales Discovery Job",
        "company": campaign.company,
        "job_type": "Discovery",
        "discovery_campaign": campaign.name,
        "status": "Queued",
        "idempotency_key": f"discovery:{campaign.name}:{frappe.generate_hash(length=10)}",
        "progress_total": len(campaign.planned_queries),
    }).insert(ignore_permissions=True)
    _enqueue_job(job.name)
    log_activity(campaign.company, "discovery_queued", job, campaign.name)
    return job.name


def next_run_date(schedule: str):
    from reckon_sales_agent.discovery.schedule import next_run

    return next_run(schedule, getdate(nowdate()))


def run_scheduled_discovery() -> None:
    """Hourly: re-plan and start campaigns whose scheduled date and time have come.

    Each run rebuilds the plan from the targeting profile (with AI expansion
    when enabled), so new keywords and locations apply; deduplication keeps
    re-runs from creating duplicates.
    """
    from frappe.utils import now_datetime

    from reckon_sales_agent.discovery.runner import build_plan
    from reckon_sales_agent.discovery.schedule import is_due
    from reckon_sales_agent.usage import NotEntitled, assert_entitled

    now = now_datetime()
    for name in frappe.get_all("Sales Discovery Campaign",
                               filters={"schedule": ["in", ["Daily", "Weekly", "Monthly"]],
                                        "status": ["!=", "Running"]}, pluck="name"):
        campaign = frappe.get_doc("Sales Discovery Campaign", name)
        if not is_due(campaign.schedule, campaign.next_run_on, campaign.get("run_at_time"), now):
            continue
        try:
            assert_entitled(campaign.company)
            build_plan(campaign)
            campaign.flags.ignore_permissions = True
            campaign.save()
            campaign.db_set({"status": "Planned", "next_run_on": next_run_date(campaign.schedule)})
            enqueue_discovery(campaign)
            frappe.db.commit()
        except NotEntitled:
            frappe.db.rollback()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Sales Agent scheduled discovery failed",
                             reference_doctype="Sales Discovery Campaign", reference_name=name)


def enqueue_research(company: str, prospect_names: list[str]) -> None:
    for start in range(0, len(prospect_names), RESEARCH_BATCH):
        batch = prospect_names[start:start + RESEARCH_BATCH]
        for name in batch:
            frappe.db.set_value("Sales Prospect", name, "research_status", "Queued", update_modified=False)
        frappe.enqueue(
            "reckon_sales_agent.jobs.research_batch",
            queue="long",
            timeout=1800,
            enqueue_after_commit=True,
            prospect_names=batch,
        )


def research_batch(prospect_names: list[str]) -> None:
    from reckon_sales_agent.research.runner import research_prospect

    for name in prospect_names:
        try:
            research_prospect(name)
        except Exception:
            frappe.db.rollback()
            frappe.db.set_value("Sales Prospect", name, "research_status", "Failed")
            frappe.log_error(title="Sales Agent research failed", reference_doctype="Sales Prospect",
                             reference_name=name)
        frappe.db.commit()
    # The last batch of a lead capture announces it (an email to the managers).
    company = frappe.db.get_value("Sales Prospect", prospect_names[0], "company") if prospect_names else None
    if company:
        from reckon_sales_agent.agents.capture_notice import safely_notify

        safely_notify(company)


def purge_expired_source_data() -> None:
    """Daily: drop fields whose source-allowed retention has passed, and old rejected prospects."""
    today = getdate(nowdate())
    for name in frappe.get_all("Sales Prospect", filters=[["retention_until", "is", "set"], ["retention_until", "<", today]], pluck="name",
                               limit=5000):
        prospect = frappe.get_doc("Sales Prospect", name)
        provenance = json.loads(prospect.provenance_json or "{}")
        updates = {}
        for field, info in list(provenance.items()):
            info = info or {}
            if info.get("retention_days") and info.get("source") != "company_website":
                updates[field] = EXPIRED_NAME if field == "business_name" else None
                provenance.pop(field)
        updates.update({"provenance_json": json.dumps(provenance, sort_keys=True), "retention_until": None})
        if "website" in updates:
            updates["domain"] = None
        if "phone" in updates:
            updates["normalized_phone"] = None
        if "business_name" in updates:
            updates["normalized_name"] = None
        prospect.db_set(updates, update_modified=False)
        log_activity(prospect.company, "source_data_expired", prospect,
                     ", ".join(sorted(k for k in updates if k not in ("provenance_json", "retention_until"))),
                     "system")
    for company in frappe.get_all("Sales Agent Settings", pluck="name"):
        days = get_settings(company).retention_days or 365
        cutoff = add_days(today, -days)
        for name in frappe.get_all("Sales Prospect", filters={"company": company, "review_status": "Rejected",
                                                              "modified": ["<", cutoff]}, pluck="name", limit=2000):
            if frappe.db.exists("Sales Campaign Member", {"prospect": name}):
                continue  # keep outreach history intact
            for doctype in ("Sales Research Report", "Sales Qualification"):
                for linked in frappe.get_all(doctype, filters={"prospect": name}, pluck="name"):
                    frappe.delete_doc(doctype, linked, ignore_permissions=True, force=True)
            frappe.delete_doc("Sales Prospect", name, ignore_permissions=True, force=True)

    from reckon_sales_agent.dataprotection.service import daily_retention_sweep

    daily_retention_sweep()
    frappe.db.commit()


def recover_stuck_jobs() -> None:
    """Hourly: fail jobs whose worker died, and re-queue jobs no worker ever picked up."""
    now = frappe.utils.now_datetime()
    cutoff = frappe.utils.add_to_date(now, hours=-3)
    for name in frappe.get_all("Sales Discovery Job", filters={"status": "Running", "modified": ["<", cutoff]},
                               pluck="name"):
        frappe.db.set_value("Sales Discovery Job", name, {"status": "Failed", "error_code": "worker_lost",
                                                          "error_detail": "No progress for 3 hours."})
    queued_cutoff = frappe.utils.add_to_date(now, minutes=-30)
    for name in frappe.get_all("Sales Discovery Job", filters={"status": "Queued", "modified": ["<", queued_cutoff]},
                               pluck="name"):
        _enqueue_job(name)  # deduplicated: harmless if it is still waiting in the queue
        frappe.db.set_value("Sales Discovery Job", name, "retry_count",
                            (frappe.db.get_value("Sales Discovery Job", name, "retry_count") or 0) + 1)
    frappe.db.commit()


def worker_status() -> dict:
    """Whether background workers are running, and whether one serves the 'long' queue."""
    try:
        from frappe.utils.background_jobs import get_workers

        workers = get_workers()
    except Exception:
        return {"known": False, "workers": 0, "long": False}
    long_workers = 0
    for worker in workers:
        try:
            names = worker.queue_names()
        except Exception:
            names = []
        if any(str(n).split(":")[-1] == "long" for n in names):
            long_workers += 1
    return {"known": True, "workers": len(workers), "long": long_workers > 0, "long_workers": long_workers}
