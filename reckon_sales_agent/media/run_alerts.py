"""Tell people when a media job finishes (Frappe side). The words come from ``media.runalert`` (pure).

``queue_alert`` is called by the job's worker; it only enqueues. ``send_finish_alert`` is the background job: it reads the
job and its Company from the database (never from its arguments), checks the Company's alert settings, checks that the
person is still allowed to see media in that Company, then writes a Notification Log entry (the bell) and sends one email
through the app's normal outbound mail path (``frappe.sendmail``, delayed so the mail queue sends it). This is an internal
note to the user, not a customer message, so it needs no approval. One alert per job (a carousel counts once).
"""

from __future__ import annotations

import frappe

from reckon_sales_agent.media import runalert
from reckon_sales_agent.media import runlog as rl
from reckon_sales_agent.media.runlog_frappe import (
    MEDIA_JOB,
    RUN_TYPES,
    VIDEO_JOB,
    FrappeRunStore,
    totals_view,
)

ACTION = "media_run_alert"
FINAL = {MEDIA_JOB: ("needs_review", "completed", "failed"), VIDEO_JOB: ("needs_review", "completed", "failed")}


def queue_alert(run_doctype: str, run_name: str) -> None:
    frappe.enqueue("reckon_sales_agent.media.run_alerts.send_finish_alert", queue="short", enqueue_after_commit=True,
                   job_id=f"rsa-media-alert-{run_name}", deduplicate=True, run_doctype=run_doctype, run_name=run_name)


def recipients(settings, requester: str, company: str, checks=None) -> list[str]:
    """Who gets the alert: the requester (when the Company's setting allows and they still may view media), plus the
    Company's own extra recipients (users or email addresses)."""
    from reckon_sales_agent.media.frappe_ports import FrappeMediaChecks

    checks = checks or FrappeMediaChecks()
    out: list[str] = []
    if runalert.flag_on(settings.get("media_alert_to_requester")) and requester and checks.user_can(company, requester, "view"):
        out.append(requester)
    for line in (settings.get("media_alert_recipients") or "").replace(",", "\n").splitlines():
        line = line.strip()
        if not line or line in out:
            continue
        if frappe.db.exists("User", line):
            from reckon_sales_agent.crm_tenancy import get_tenant_company

            if not checks.user_can(company, line, "view") and get_tenant_company(line) != company:
                continue          # a user of another Company never receives this Company's media alert
        elif "@" not in line:
            continue
        out.append(line)
    return out


def _email_of(user: str) -> str | None:
    if "@" in user and not frappe.db.exists("User", user):
        return user
    email, enabled = frappe.db.get_value("User", user, ["email", "enabled"]) or (None, 0)
    return email if enabled and email and "@" in email else None


def facts_for(run_doctype: str, job: dict, company: str) -> runalert.AlertFacts:
    from frappe.utils import get_url

    steps = FrappeRunStore().steps(company, run_doctype, job["name"])
    t = rl.totals(steps)
    status = job.get("status") or ""
    outcome = runalert.outcome_for(status, job.get("error_message") or "", job.get("error_code") or "")
    kind = "video" if run_doctype == VIDEO_JOB else "carousel" if job.get("asset_type") == "carousel" else "image"
    slug = run_doctype.lower().replace(" ", "-")
    return runalert.AlertFacts(
        outcome=outcome, kind=kind, what=rl.excerpt(job.get("brief") or "", 60), company=company, models=t.models,
        input_tokens=t.input_tokens, output_tokens=t.output_tokens, cache_tokens=t.cache_tokens, ai_cost=t.ai_cost,
        total_cost=t.total_cost, price_missing=t.price_missing, seconds=t.seconds, retries=t.retries,
        reason=job.get("error_message") or "", link=get_url(f"/desk/{slug}/{job['name']}"))


def send_finish_alert(run_doctype: str, run_name: str) -> str:
    """Background job. Returns what it did: sent, off, skipped, nobody."""
    from reckon_sales_agent.usage import get_settings, log_activity

    if run_doctype not in RUN_TYPES:
        return "skipped"
    fields = ["name", "company", "status", "requested_by", "brief", "error_message", "error_code"]
    if run_doctype != VIDEO_JOB:
        fields.append("asset_type")                           # a video job has no such column
    job = frappe.db.get_value(run_doctype, run_name, fields, as_dict=True)
    if not job or not job.company or job.status not in FINAL[run_doctype]:
        return "skipped"
    company = job.company                                    # always from the record, never from the caller
    settings = get_settings(company)
    if not runalert.flag_on(settings.get("media_alert_enabled")):
        return "off"
    if frappe.db.exists("Sales Agent Activity", {"company": company, "action": ACTION, "reference_doctype": run_doctype,
                                                 "reference_name": run_name}):
        return "skipped"                                      # already told them
    people = recipients(settings, job.requested_by, company)
    if not people:
        return "nobody"
    facts = facts_for(run_doctype, job, company)
    subject, text, html = runalert.compose(facts)
    for who in people:
        if frappe.db.exists("User", who):
            frappe.get_doc({"doctype": "Notification Log", "for_user": who, "type": "Alert", "subject": subject,
                            "email_content": html, "document_type": run_doctype, "document_name": run_name,
                            "from_user": "Administrator"}).insert(ignore_permissions=True)
        email = _email_of(who)
        if email:
            frappe.sendmail(recipients=[email], subject=subject, message=html, delayed=True,
                            reference_doctype=run_doctype, reference_name=run_name)
    log_activity(company, ACTION, frappe.get_doc(run_doctype, run_name), f"{facts.outcome}: {rl.money(facts.total_cost)}",
                 actor_type="system")
    frappe.db.commit()
    return "sent"


def view_totals(company: str, run_doctype: str, run_name: str) -> dict:
    return totals_view(rl.totals(FrappeRunStore().steps(company, run_doctype, run_name)))
