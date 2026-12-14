"""Runtime observability: structured, secret-free log events and ``metrics_snapshot`` (consumed by stream S6).

Log events (logger ``reckon_sales_agent.runtime``, one JSON object per line, always with ``trace_id``):
    graph_started, graph_finished, graph_failed, checkpoint_recovered, max_iterations, approval_wait

Every event has ``event``, ``trace_id``, ``at`` (ISO UTC) and the fields the call site passes (``execution_id``,
``tenant_id``, ``status``, ``duration_seconds``, ``cost`` ...). Values are scalars only; keys and values that look like
credentials, tokens or signed URLs are dropped or replaced, and text is cut short. Nothing here reads or logs state
inputs, evidence, prompts or customer data.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

from reckon_sales_agent.runtime import state as st

logger = logging.getLogger("reckon_sales_agent.runtime")

EVENTS = ("graph_started", "graph_finished", "graph_failed", "checkpoint_recovered", "max_iterations", "approval_wait")
MAX_VALUE = 200


def scrub(fields: dict[str, Any]) -> dict[str, Any]:
    """Scalars only, no credential-like keys or values, short text."""
    clean: dict[str, Any] = {}
    for key, value in fields.items():
        key = str(key)[:60]
        if st._SECRET_KEY.search(key):
            continue
        if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
            clean[key] = value
        elif isinstance(value, str):
            clean[key] = "[removed]" if st._SECRET_VALUE.search(value) else value[:MAX_VALUE]
    return clean


def log_event(event: str, *, trace_id: str, **fields: Any) -> dict[str, Any]:
    """Emit one event and return the record (tests read it). Never raises: logging must not stop a run."""
    record = {"event": event, "trace_id": str(trace_id or "")[:64],
              "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **scrub(fields)}
    try:
        logger.info(json.dumps(record, sort_keys=True, default=str))
    except Exception:  # pragma: no cover - logging problems never reach the run
        pass
    return record


# --------------------------------------------------------------------------- metrics


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct / 100 * (len(ordered) - 1)))))
    return round(ordered[index], 2)


def _stats(values: list[float]) -> dict[str, float]:
    return {"count": len(values), "avg": round(sum(values) / len(values), 2) if values else 0.0,
            "p50": _percentile(values, 50), "p95": _percentile(values, 95), "max": round(max(values), 2) if values else 0.0}


def approval_wait_total(summary: Any) -> float:
    """Seconds the run's finished approvals took, as the execution service recorded them in ``summary``."""
    if isinstance(summary, str):
        try:
            summary = json.loads(summary or "{}")
        except ValueError:
            return 0.0
    return float(summary.get("approval_wait_seconds") or 0) if isinstance(summary, dict) else 0.0


def summarise(rows: list[dict], now: float, window_days: int = 7) -> dict:
    """Pure core of ``metrics_snapshot``: ``rows`` are Agent Execution records as the repo returns them."""
    by_status = {status: 0 for status in st.STATUSES}
    durations, waits, waiting_now = [], [], []
    stale = recovered = 0
    est = act = 0.0
    for row in rows:
        status = row.get("status")
        by_status[status] = by_status.get(status, 0) + 1
        est += float(row.get("estimated_cost") or 0)
        act += float(row.get("actual_cost") or 0)
        recovered += max(int(row.get("run_count") or 0) - 1, 0) if status in st.TERMINAL else 0
        if status in st.TERMINAL and row.get("started_epoch") and row.get("finished_epoch"):
            durations.append(max(float(row["finished_epoch"]) - float(row["started_epoch"]), 0.0))
        if status == st.WAITING_APPROVAL and row.get("approval_expires"):
            waiting_now.append(max(now - (float(row["approval_expires"]) - 72 * 3600), 0.0))
        total_wait = approval_wait_total(row.get("summary"))
        if total_wait:
            waits.append(total_wait)
        if status == st.RUNNING and row.get("heartbeat") and now - float(row["heartbeat"]) > 300:
            stale += 1
    finished = by_status[st.COMPLETED] + by_status[st.FAILED] + by_status[st.TIMED_OUT]
    return {
        "generated_at": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "window_days": window_days, "total": len(rows), "by_status": by_status,
        "active": {s: by_status[s] for s in (st.QUEUED, st.RUNNING, st.WAITING_APPROVAL)},
        "stale_running": stale, "recovered_runs": recovered,
        "failure_rate": round((by_status[st.FAILED] + by_status[st.TIMED_OUT]) / finished, 4) if finished else 0.0,
        "duration_seconds": _stats(durations),
        "approval_wait_seconds": {**_stats(waits), "waiting_now": len(waiting_now),
                                  "oldest_waiting": round(max(waiting_now), 2) if waiting_now else 0.0},
        "cost": {"estimated": round(est, 4), "actual": round(act, 4)},
    }


def metrics_snapshot(company: str | None = None, days: int = 7, *, repo=None, now: float | None = None) -> dict:
    """Counts and durations from Agent Execution rows. Stable shape for the observability stream (S6).

    ``company`` limits to one Company (None: every Company, for platform staff and the scheduler only).
    Returns::

        {"generated_at": ISO UTC, "window_days": int, "total": int,
         "by_status": {queued|running|waiting_approval|completed|failed|cancelled|timed_out: int},
         "active": {"queued": int, "running": int, "waiting_approval": int},
         "stale_running": int,              # running with no heartbeat for 5 minutes
         "recovered_runs": int,             # finished runs that needed the recovery sweep or a resume
         "failure_rate": float,             # (failed + timed_out) / (completed + failed + timed_out)
         "duration_seconds": {"count","avg","p50","p95","max"},         # finished runs, started to finished
         "approval_wait_seconds": {"count","avg","p50","p95","max",     # finished approvals, per run total
                                   "waiting_now": int, "oldest_waiting": float},
         "cost": {"estimated": float, "actual": float}}
    """
    now = now if now is not None else time.time()
    if repo is None:
        from reckon_sales_agent.runtime.ports import FrappeRepo

        repo = FrappeRepo()
    rows = repo.list_runs(company, since=now - days * 86400, limit=5000)
    return summarise(rows, now, days)
