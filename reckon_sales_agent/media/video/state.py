"""Video job and scene state machines (pure). Statuses are the contract's ``VideoJobStatus``.

queued -> generating_scenes -> voice -> assembling -> quality_check -> needs_review. After needs_review the Drive
upload and the final states are tracked on the paired Media Generation Job (see ``service._final_status``).
A failed job returns to ``queued`` only through ``retry_scene`` or ``retry_job`` (a sweep re-queue is for stuck ones),
or ends as ``cancelled``.
"""

from __future__ import annotations

STATUSES = ("queued", "storyboard_review", "generating_scenes", "voice", "assembling", "quality_check",
            "needs_review", "uploading", "completed", "failed", "cancelled")
TRANSITIONS: dict[str, frozenset[str]] = {
    "storyboard_review": frozenset({"queued", "cancelled", "failed"}),
    "queued": frozenset({"generating_scenes", "voice", "assembling", "cancelled", "failed"}),
    "generating_scenes": frozenset({"queued", "voice", "assembling", "cancelled", "failed"}),
    "voice": frozenset({"queued", "assembling", "cancelled", "failed"}),
    "assembling": frozenset({"queued", "quality_check", "cancelled", "failed"}),
    "quality_check": frozenset({"needs_review", "cancelled", "failed"}),
    "needs_review": frozenset({"uploading", "cancelled", "failed"}),
    "uploading": frozenset({"completed", "failed"}),
    "failed": frozenset({"queued", "cancelled"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}
RUNNING = ("generating_scenes", "voice", "assembling", "quality_check")
TERMINAL = frozenset({"completed", "cancelled"})

SCENE_STATUSES = ("pending", "generating", "done", "failed", "cancelled")
SCENE_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"generating", "cancelled", "failed"}),
    "generating": frozenset({"done", "failed", "cancelled", "pending"}),
    "done": frozenset({"pending", "cancelled"}),          # back to pending only for an explicit retry
    "failed": frozenset({"pending", "cancelled"}),
    "cancelled": frozenset(),
}


def can_move(current: str, new: str) -> bool:
    return current == new or new in TRANSITIONS.get(current, frozenset())


def can_move_scene(current: str, new: str) -> bool:
    return current == new or new in SCENE_TRANSITIONS.get(current, frozenset())
