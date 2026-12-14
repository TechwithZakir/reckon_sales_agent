"""What the agent-run API shows people (pure). No plan inputs, no pending-decision internals, no evidence text."""

from __future__ import annotations

import json
from typing import Any

from reckon_sales_agent.runtime import state as st

SUMMARY_KEYS = ("name", "company", "status", "trace_id", "objective", "iteration_count", "estimated_cost", "actual_cost",
                "error_summary", "approval_action", "approval_expires", "campaign_id")
DETAIL_KEYS = SUMMARY_KEYS + ("approval_fingerprint", "summary", "run_count", "started_epoch", "finished_epoch")

STEP_LABELS = {
    "research_market": "Research your market", "research_company": "Research a company",
    "generate_draft": "Write the campaign messages", "draft_campaign": "Write a pilot campaign",
    "draft_replies": "Draft replies", "generate_media": "Make a picture", "generate_video": "Plan a video",
    "launch_campaign": "Start the campaign", "send_approved_message": "Send the approved messages",
    "analyze_campaign": "Measure the campaign",
}


def parse_summary(value: Any) -> dict:
    """``summary`` is a dict ``{"tasks": [...], "approval_wait_seconds": n}``; older rows held just the task list."""
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except ValueError:
            return {"tasks": []}
    if isinstance(value, list):
        return {"tasks": value}
    return value if isinstance(value, dict) else {"tasks": []}


def build_steps(plan: list[dict], summary: Any, run_status: str, error: str | None = None) -> list[dict]:
    """One row per planned step with what happened to it. The last result recorded for a step wins (a step that paused
    for approval and then ran has two results)."""
    last: dict[int, dict] = {}
    for item in parse_summary(summary).get("tasks", []):
        try:
            last[int(str(item.get("task", "")).rsplit(":", 1)[1])] = item
        except (IndexError, ValueError):
            continue
    steps = []
    open_index = None
    for index, task in enumerate(plan):
        item = last.get(index)
        status = (item or {}).get("status") or "pending"
        if status == "needs_approval" and run_status != st.WAITING_APPROVAL:
            status = "blocked" if run_status in st.TERMINAL else "pending"
        if status == "pending" and open_index is None and run_status in (st.RUNNING, st.QUEUED):
            open_index = index
            status = "next"
        steps.append({"index": index, "agent": task.get("agent"), "action": task["action"],
                      "label": STEP_LABELS.get(task["action"], task["action"].replace("_", " ")),
                      "status": status, "needs_approval": bool(task.get("requires_review")),
                      "note": (item or {}).get("note", "")})
    if error and run_status in (st.FAILED, st.TIMED_OUT, st.CANCELLED):
        for row in steps:
            if row["status"] in ("failed", "blocked") and not row["note"]:
                row["note"] = error[:200]
    return steps


def first_incomplete(plan: list[dict], summary: Any) -> int:
    """Index of the first step that did not complete: where a retry starts."""
    steps = build_steps(plan, summary, st.FAILED)
    for row in steps:
        if row["status"] != "completed":
            return row["index"]
    return len(plan)


def summary_view(rec: dict) -> dict:
    return {k: rec.get(k) for k in SUMMARY_KEYS}


def detail_view(rec: dict) -> dict:
    out = {k: rec.get(k) for k in DETAIL_KEYS if k != "summary"}
    summary = parse_summary(rec.get("summary"))
    out["summary"] = summary.get("tasks", [])
    out["approval_wait_seconds"] = float(summary.get("approval_wait_seconds") or 0)
    out["steps"] = build_steps(rec.get("plan") or [], summary, rec.get("status"), rec.get("error_summary"))
    return out
