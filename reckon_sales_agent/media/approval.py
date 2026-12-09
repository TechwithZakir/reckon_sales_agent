"""Approval rules for media revisions (pure). Approval is a permission boundary, per revision, never a confidence score.

draft -> pending_approval -> approved | rejected. A revision whose quality check failed can be rejected but never
approved. The decider must be allowed to approve in the asset's Company (checked by the service through ``Checks``).
"""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import ValidationFailed

STATUSES = ("draft", "pending_approval", "approved", "rejected")
TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"pending_approval", "rejected"}),
    "pending_approval": frozenset({"approved", "rejected"}),
    "approved": frozenset(),
    "rejected": frozenset(),
}
DECISION_STATUS = {"approve": "approved", "reject": "rejected"}


def can_move(current: str, new: str) -> bool:
    return new in TRANSITIONS.get(current, frozenset())


def require_move(current: str, new: str) -> None:
    if not can_move(current, new):
        raise ValidationFailed("This picture can no longer be changed that way.", f"{current} -> {new}")


def check_can_decide(revision: dict, decision: str) -> str:
    """The status a decision leads to, or ValidationFailed (plain words). ``revision`` is the stored row."""
    if decision not in DECISION_STATUS:
        raise ValidationFailed("Choose approve or reject.", f"decision {decision!r}")
    status = revision.get("approval_status")
    if status in ("approved", "rejected"):
        raise ValidationFailed("A decision was already made for this version.", f"already {status}")
    if decision == "approve" and revision.get("quality_status") == "failed":
        notes = (revision.get("quality_notes") or "").strip().splitlines()
        why = f" {notes[0]}" if notes else ""
        raise ValidationFailed("This picture failed an automatic check, so it cannot be approved." + why,
                               "quality failed")
    return DECISION_STATUS[decision]


# Generation job status machine (contracts/media.py JobStatus). ``failed`` can resume only at the upload step.
JOB_STATUSES = ("queued", "generating", "quality_check", "needs_review", "uploading", "completed", "failed", "cancelled")
JOB_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"generating", "cancelled", "failed"}),
    "generating": frozenset({"quality_check", "cancelled", "failed"}),
    "quality_check": frozenset({"needs_review", "cancelled", "failed"}),
    "needs_review": frozenset({"uploading", "cancelled", "failed"}),
    "uploading": frozenset({"completed", "failed"}),
    "failed": frozenset({"uploading"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}
JOB_TERMINAL = frozenset({"completed", "cancelled"})


def can_move_job(current: str, new: str) -> bool:
    return current == new or new in JOB_TRANSITIONS.get(current, frozenset())
