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
            job = None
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
            if mark and job is not None:
                try:
                    mark(job_id, "Failed")      # visible to the observability stream as a cleanup failure
                except Exception:  # noqa: BLE001
                    pass
    return report


def run_cleanup() -> dict:
    """Scheduler entry point (add to hooks ``scheduler_events['hourly']``): the orphan sweep and the crash
    reconciliation in one pass. Jobs listed under ``resume`` stopped part-way; the media recovery job re-runs their
    Drive stages (the workspace is kept until Drive has confirmed the file)."""
    import frappe

    from reckon_sales_agent.storage.frappe_adapters import FrappeJobStore, workspace_manager

    manager = workspace_manager()
    if manager is None:
        return {"skipped": "no scratch root"}
    store = FrappeJobStore()
    result = reconcile_orphans(manager, store.load, mark=store.mark_cleanup)
    frappe.db.commit()
    if result["errors"]:
        frappe.log_error(title="Drive workspace cleanup errors", message="\n".join(result["errors"][:50]))
    return {"removed": len(result["removed"]), "kept": len(result["kept"]), "resume": len(result["resume"]),
            "errors": len(result["errors"])}


def reconcile_orphans(workspaces: WorkspaceManager, lookup: Callable[[str], s.JobSnapshot | None],
                      mark: Callable[[str, str], None] | None = None, now: float | None = None,
                      stale_seconds: float = 3600) -> dict:
    """Scratch reconciliation after a worker crash (blueprint 8.6): one pass that sorts every workspace into

    * ``removed``  - safe to delete (finished and verified in Drive, orphaned for longer than the retention, expired);
    * ``resume``   - a job that stopped part-way (its worker died) with its temporary file still needed: the upload
                     can be run again and the file is kept until Drive has confirmed it;
    * ``kept``     - recent work that may still be running.

    Nothing is deleted before Drive confirmed the file (``drive_verified``) unless the retention window has passed.
    The result also counts what the observability stream needs.
    """
    now = now or time.time()
    report = sweep(workspaces, lookup, mark, now)
    resume = []
    for job_id in report.kept:
        job = lookup(job_id)
        if job is None or job.status in (s.COMPLETED, s.QUEUED, s.GENERATING):
            continue
        try:
            idle = workspaces.age_seconds(job_id, now)
        except OSError:
            continue
        if idle > stale_seconds and job.status != s.FAILED:
            resume.append(job_id)       # stuck mid-pipeline: needs another run of the Drive stages
    return {"removed": list(report.removed), "kept": list(report.kept), "resume": resume,
            "errors": list(report.errors),
            "orphans_removed": sum(1 for j in report.removed if lookup(j) is None)}
