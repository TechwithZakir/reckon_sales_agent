"""Media Studio metrics for the observability stream (blueprint 6.4, 8.6, 8.7).

``media_metrics_snapshot()`` returns plain counts; it never returns prompts, file names, tokens or Drive ids. The
aggregation (``build_snapshot``) is pure and tested without Frappe. The default source reads Frappe lazily, on the
calling thread only.

Shape of the snapshot (all numbers are ints unless noted; every key is always present)::

    {
      "generated_at": "2026-12-13 10:00:00",            # UTC
      "jobs_by_status": {"queued": 0, "generating": 0, "quality_check": 0, "needs_review": 0, "uploading": 0,
                         "completed": 0, "failed": 0, "cancelled": 0},
      "images_generated": 0,                            # reconciled image usage rows
      "cost": {"total": 0.0, "by_provider": {"openai": 0.0}, "currency": "USD"},          # floats, all time
      "fallback_count": 0, "provider_calls": 0, "fallback_rate": 0.0,                       # rate is a float 0..1
      "provider_errors": {"429": 0, "5xx": 0, "timeout": 0, "other": 0},
      "provider_latency_ms": {"count": 0, "avg": 0, "max": 0},
      "uploads": {"failures": 0, "retries": 0, "verification_failures": 0},
      "orphaned_temp_files": 0,                         # scratch workspaces that belong to no job
      "revoked_connections": 0,                         # Media Storage Connection rows that are Revoked or Expired
      "cleanup_failures": 0                             # Media Processing Job rows whose cleanup failed
    }
"""

from __future__ import annotations

import importlib
import re
import time
from typing import Protocol

JOB_STATUSES = ("queued", "generating", "quality_check", "needs_review", "uploading", "completed", "failed", "cancelled")
ERROR_KINDS = ("429", "5xx", "timeout", "other")
_STATUS_IN_DETAIL = re.compile(r"(?:status=|\b)(\d{3})\b")


def classify_provider_error(exc: BaseException) -> str:
    """429, 5xx, timeout or other, from a typed error (its detail holds ``status=NNN``, set by the adapters)."""
    if type(exc).__name__ == "Timeout":
        return "timeout"
    match = _STATUS_IN_DETAIL.search(str(getattr(exc, "detail", "") or ""))
    if match:
        code = int(match.group(1))
        if code == 429:
            return "429"
        if code == 408:
            return "timeout"
        if code >= 500:
            return "5xx"
    return "other"


class MetricsSource(Protocol):
    def jobs_by_status(self) -> dict[str, int]: ...
    def usage_totals(self) -> dict: ...          # images, total, by_provider
    def metric_totals(self) -> dict: ...         # fallbacks, calls, errors{kind: n}, latencies [ms]
    def upload_totals(self) -> dict: ...         # failures, retries, verification_failures
    def orphaned_temp_files(self) -> int: ...
    def revoked_connections(self) -> int: ...
    def cleanup_failures(self) -> int: ...


def build_snapshot(source: MetricsSource, now: float | None = None) -> dict:
    statuses = {status: 0 for status in JOB_STATUSES}
    statuses.update({k: int(v) for k, v in source.jobs_by_status().items() if k in statuses})
    usage, metrics, uploads = source.usage_totals(), source.metric_totals(), source.upload_totals()
    calls, fallbacks = int(metrics.get("calls", 0)), int(metrics.get("fallbacks", 0))
    latencies = [int(x) for x in metrics.get("latencies", []) if x]
    errors = {kind: int((metrics.get("errors") or {}).get(kind, 0)) for kind in ERROR_KINDS}
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now or time.time())),
        "jobs_by_status": statuses,
        "images_generated": int(usage.get("images", 0)),
        "cost": {"total": round(float(usage.get("total", 0.0)), 6),
                 "by_provider": {k: round(float(v), 6) for k, v in (usage.get("by_provider") or {}).items()},
                 "currency": "USD"},
        "fallback_count": fallbacks, "provider_calls": calls,
        "fallback_rate": round(fallbacks / calls, 4) if calls else 0.0,
        "provider_errors": errors,
        "provider_latency_ms": {"count": len(latencies), "avg": round(sum(latencies) / len(latencies)) if latencies else 0,
                                "max": max(latencies, default=0)},
        "uploads": {"failures": int(uploads.get("failures", 0)), "retries": int(uploads.get("retries", 0)),
                    "verification_failures": int(uploads.get("verification_failures", 0))},
        "orphaned_temp_files": int(source.orphaned_temp_files()),
        "revoked_connections": int(source.revoked_connections()),
        "cleanup_failures": int(source.cleanup_failures()),
    }


def media_metrics_snapshot(source: MetricsSource | None = None, now: float | None = None) -> dict:
    """The snapshot described in the module docstring. With no ``source`` it reads this site's Frappe data."""
    return build_snapshot(source or FrappeMetricsSource(), now)


class FrappeMetricsSource:
    """Counts straight from the database (indexed filters, no document loads). Runs on the caller's thread."""

    def __init__(self):
        self.frappe = importlib.import_module("frappe")

    def _count(self, doctype: str, filters: dict) -> int:
        return int(self.frappe.db.count(doctype, filters))

    def jobs_by_status(self):
        rows = self.frappe.db.sql("select status, count(*) from `tabMedia Generation Job` group by status")
        return {status: count for status, count in rows}

    def usage_totals(self):
        rows = self.frappe.db.sql(
            "select provider, count(*), coalesce(sum(actual_cost), 0) from `tabMedia Generation Usage` "
            "where status = 'Reconciled' and ifnull(row_type, 'Usage') != 'Metric' group by provider")
        by_provider = {provider or "unknown": float(total) for provider, _n, total in rows}
        images = self.frappe.db.sql(
            "select count(*) from `tabMedia Generation Usage` where status = 'Reconciled' and category = 'image' "
            "and ifnull(row_type, 'Usage') != 'Metric'")[0][0]
        return {"images": images, "total": sum(by_provider.values()), "by_provider": by_provider}

    def metric_totals(self):
        rows = self.frappe.db.sql(
            "select category, unit, coalesce(sum(quantity), 0), max(latency_ms) from `tabMedia Generation Usage` "
            "where row_type = 'Metric' group by category, unit")
        out = {"fallbacks": 0, "calls": 0, "errors": {}, "latencies": []}
        for category, unit, quantity, _latency in rows:
            if category == "fallback":
                out["fallbacks"] += int(quantity)
            elif category == "provider_call":
                out["calls"] += int(quantity)
            elif category == "provider_error":
                out["errors"][unit] = out["errors"].get(unit, 0) + int(quantity)
        out["latencies"] = [int(r[0]) for r in self.frappe.db.sql(
            "select latency_ms from `tabMedia Generation Usage` where row_type = 'Metric' and category = 'latency' "
            "order by creation desc limit 1000")]
        return out

    def upload_totals(self):
        failures = self._count("Media Processing Job", {"status": "FAILED", "failed_at_state": ["in", ["DRIVE_UPLOAD", "DRIVE_VERIFICATION"]]})
        retries = self.frappe.db.sql("select coalesce(sum(attempts), 0) from `tabMedia Processing Job`")[0][0]
        verification = self.frappe.db.sql(
            "select count(*) from `tabMedia Processing Job` where error_detail like %s", ("%read-back%",))[0][0]
        return {"failures": failures, "retries": int(retries), "verification_failures": verification}

    def orphaned_temp_files(self):
        from reckon_sales_agent.storage.frappe_adapters import workspace_manager

        manager = workspace_manager()
        if manager is None:
            return 0
        known = set(self.frappe.get_all("Media Processing Job", pluck="name"))
        return sum(1 for job_id in manager.list_job_ids() if job_id not in known)

    def revoked_connections(self):
        return self._count("Media Storage Connection", {"status": ["in", ["Revoked", "Expired"]]})

    def cleanup_failures(self):
        return self._count("Media Processing Job", {"cleanup_status": "Failed"})
