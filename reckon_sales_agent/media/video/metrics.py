"""Video and voice metrics for observability (design 16.1: video seconds, TTS/STT usage, cost, failures).

``video_metrics_snapshot(company=None, days=30)`` is read by ``observability.metrics`` (key ``video``). With a Company it
counts only that Company's rows (the server decides the Company). It reads the Frappe tables on the caller's thread and
returns plain numbers, never text from a job (no brief, script or subtitle text).

Shape::

    {"window_days": 30, "generated_at": 1765000000.0, "scope": "platform" | "company",
     "video_seconds_generated": 120.0,        # scene seconds actually paid for (reconciled usage rows)
     "tts_characters": 3400,                  # voiceover characters actually paid for
     "stt_minutes": 1.5,                      # transcription minutes actually paid for
     "cost": {"video": 1.2, "tts": 0.05, "stt": 0.01, "total": 1.26},     # USD, reconciled rows
     "jobs": {"total": 9, "completed": 5, "needs_review": 1, "failed": 2, "cancelled": 1, "active": 0},
     "failure_rate": 0.2222,                  # failed / (completed + needs_review + failed)
     "failures_by_step": {"scenes": 1, "assembly": 1},                    # setup, scenes, voice, assembly, quality_check
     "render_queue_wait": {"jobs": 3, "average_seconds": 12.0, "max_seconds": 40.0}}   # time waiting for the one render slot
"""

from __future__ import annotations

import importlib
import time
from dataclasses import dataclass, field
from typing import Protocol

CATEGORIES = {"video_sec": "video", "tts_char": "tts", "stt_sec": "stt"}
DONE, ACTIVE_NOT = {"completed", "needs_review", "uploading"}, {"completed", "needs_review", "uploading", "failed",
                                                                 "cancelled", "storyboard_review"}


class MetricsSource(Protocol):
    def jobs(self, company: str | None, since: float) -> list[dict]: ...      # status, failed_step, render_wait_seconds
    def usage(self, company: str | None, since: float) -> list[dict]: ...     # category, quantity, actual_cost, status


@dataclass
class MemoryMetricsSource:
    """For tests and callers that already hold the rows."""
    job_rows: list[dict] = field(default_factory=list)
    usage_rows: list[dict] = field(default_factory=list)

    def jobs(self, company, since):
        return [r for r in self.job_rows if (not company or r.get("company") == company)]

    def usage(self, company, since):
        return [r for r in self.usage_rows if (not company or r.get("company") == company)]


def build_snapshot(source: MetricsSource, company: str | None = None, days: int = 30, now: float | None = None) -> dict:
    stamp = time.time() if now is None else now
    since = stamp - days * 86400
    jobs, usage = source.jobs(company, since), source.usage(company, since)
    seconds = chars = stt_seconds = 0.0
    cost = {"video": 0.0, "tts": 0.0, "stt": 0.0}
    for row in usage:
        if str(row.get("status") or "").lower() != "reconciled" or row.get("category") not in CATEGORIES:
            continue
        kind, quantity = CATEGORIES[row["category"]], float(row.get("quantity") or 0)
        cost[kind] += float(row.get("actual_cost") or 0)
        if kind == "video":
            seconds += quantity
        elif kind == "tts":
            chars += quantity
        else:
            stt_seconds += quantity             # stored in seconds even though the price unit is the minute
    counts = {"total": len(jobs), "completed": 0, "needs_review": 0, "failed": 0, "cancelled": 0, "active": 0}
    steps: dict[str, int] = {}
    waits = []
    for row in jobs:
        status = str(row.get("status") or "")
        if status in counts and status != "total":
            counts[status] += 1
        elif status == "uploading":
            counts["needs_review"] += 1
        elif status not in ACTIVE_NOT:
            counts["active"] += 1
        if status == "failed":
            step = str(row.get("failed_step") or "setup")
            steps[step] = steps.get(step, 0) + 1
        wait = float(row.get("render_wait_seconds") or 0)
        if wait > 0:
            waits.append(wait)
    judged = counts["completed"] + counts["needs_review"] + counts["failed"]
    return {
        "window_days": days, "generated_at": stamp, "scope": "company" if company else "platform",
        "video_seconds_generated": round(seconds, 3), "tts_characters": int(chars),
        "stt_minutes": round(stt_seconds / 60.0, 3),
        "cost": {**{k: round(v, 6) for k, v in cost.items()}, "total": round(sum(cost.values()), 6)},
        "jobs": counts, "failure_rate": round(counts["failed"] / judged, 4) if judged else 0.0,
        "failures_by_step": dict(sorted(steps.items())),
        "render_queue_wait": {"jobs": len(waits), "average_seconds": round(sum(waits) / len(waits), 3) if waits else 0.0,
                              "max_seconds": round(max(waits), 3) if waits else 0.0},
    }


class FrappeMetricsSource:
    def __init__(self):
        self.frappe = importlib.import_module("frappe")

    def jobs(self, company, since):
        filters = {"modified": [">=", self.frappe.utils.get_datetime(since)]}
        if company:
            filters["company"] = company
        return self.frappe.get_all("Video Generation Job", filters=filters, limit_page_length=5000,
                                   fields=["company", "status", "failed_step", "render_wait_seconds"])

    def usage(self, company, since):
        filters = {"category": ["in", list(CATEGORIES)], "modified": [">=", self.frappe.utils.get_datetime(since)]}
        if company:
            filters["company"] = company
        return self.frappe.get_all("Media Generation Usage", filters=filters, limit_page_length=20000,
                                   fields=["company", "category", "quantity", "actual_cost", "status"])


def video_metrics_snapshot(company: str | None = None, days: int = 30, source: MetricsSource | None = None,
                           now: float | None = None) -> dict:
    return build_snapshot(source or FrappeMetricsSource(), company, int(days), now)
