"""Orphan sweep and retention for temporary workspaces (ADR-009, RSA-606).

A workspace is removed only when it is safe: its job completed, its file is verified in Drive, it belongs to no
job, or it is older than the retention. Nothing outside the scratch root is ever touched. ``run_cleanup`` is the
scheduler entry point (hourly) and never raises for one bad directory.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from reckon_sales_agent.storage import schema as s
from reckon_sales_agent.storage.workspace import WorkspaceManager


@dataclass
class SweepReport:
    removed: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def sweep(workspaces: WorkspaceManager, lookup: Callable[[str], s.JobSnapshot | None],
          mark: Callable[[str, str], None] | None = None, now: float | None = None) -> SweepReport:
    """Remove safe-to-delete workspaces. ``lookup(job_id)`` returns the job or None (orphan)."""
    report, now = SweepReport(), now or time.time()
    for job_id in workspaces.list_job_ids():
        try:
            job = lookup(job_id)
            expired = workspaces.is_expired(job_id, now)
            if job is None:
                reason = "Orphan" if expired else None            # a job record may still be committing
            elif job.status == s.COMPLETED or job.drive_verified:
                reason = "Done"                                   # Drive holds the verified copy
            elif expired:
                reason = "Expired"
            else:
                reason = None
            if reason is None:
                report.kept.append(job_id)
                continue
            workspaces.release(job_id)
            report.removed.append(job_id)
            if mark and job is not None:
                mark(job_id, reason)
        except Exception as exc:  # noqa: BLE001
            report.errors.append(f"{job_id}: {type(exc).__name__}")
    return report


def run_cleanup() -> dict:
    """Scheduler entry point (add to hooks ``scheduler_events['hourly']``)."""
    import frappe

    from reckon_sales_agent.storage.frappe_adapters import FrappeJobStore, workspace_manager

    manager = workspace_manager()
    if manager is None:
        return {"skipped": "no scratch root"}
    store = FrappeJobStore()
    report = sweep(manager, store.load, mark=store.mark_cleanup)
    frappe.db.commit()
    if report.errors:
        frappe.log_error(title="Drive workspace cleanup errors", message="\n".join(report.errors[:50]))
    return {"removed": len(report.removed), "kept": len(report.kept), "errors": len(report.errors)}
