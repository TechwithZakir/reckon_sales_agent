"""Graph state (contracts.md section 3). Ids and small summaries only: never documents, credentials or media bytes."""

from __future__ import annotations

import re
from typing import Any, TypedDict

# execution_status values (contracts.md section 3)
QUEUED, RUNNING, WAITING_APPROVAL = "queued", "running", "waiting_approval"
COMPLETED, FAILED, CANCELLED, TIMED_OUT = "completed", "failed", "cancelled", "timed_out"
STATUSES = (QUEUED, RUNNING, WAITING_APPROVAL, COMPLETED, FAILED, CANCELLED, TIMED_OUT)
TERMINAL = frozenset({COMPLETED, FAILED, CANCELLED, TIMED_OUT})

# Allowed moves. A terminal run never restarts; a stale "running" run goes back to "queued" for recovery.
TRANSITIONS: dict[str, frozenset[str]] = {
    QUEUED: frozenset({RUNNING, CANCELLED, FAILED, TIMED_OUT}),
    RUNNING: frozenset({WAITING_APPROVAL, COMPLETED, FAILED, CANCELLED, TIMED_OUT, QUEUED}),
    WAITING_APPROVAL: frozenset({RUNNING, QUEUED, CANCELLED, FAILED, TIMED_OUT}),
    COMPLETED: frozenset(), FAILED: frozenset(), CANCELLED: frozenset(), TIMED_OUT: frozenset(),
}

STATUS_LABELS_TO_STATE = {"Queued": QUEUED, "Running": RUNNING, "Waiting for approval": WAITING_APPROVAL,
                          "Completed": COMPLETED, "Failed": FAILED, "Cancelled": CANCELLED, "Timed out": TIMED_OUT}

DEFAULT_MAX_ITERATIONS = 12
DEFAULT_TIMEOUT_SECONDS = 1800
STATE_VERSION = 1

MAX_TEXT = 500  # summaries only
MAX_ITEMS = 200

_SECRET_KEY = re.compile(r"(secret|token|password|passwd|api[_-]?key|authorization|credential|signed[_-]?url|bearer)", re.I)
_SECRET_VALUE = re.compile(r"(X-Goog-Signature=|[?&]token=|Bearer\s+[A-Za-z0-9._-]{16,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,})")


class StateError(ValueError):
    pass


class SalesAgentState(TypedDict, total=False):
    state_version: int
    tenant_id: str            # Company
    user_id: str
    execution_id: str
    campaign_id: str | None
    objective: str
    plan: list[dict]          # [{"agent", "action", "input_data"}]
    active_agent: str | None
    agent_results: list[dict]  # AgentExecutionResult as dicts, one per task
    evidence: list[dict]
    approval_status: str       # none | pending | approved | rejected
    approval_fingerprint: str | None
    approved_by: str | None   # the person who approved the paused step (an id, never a credential)
    budget_limit: float | None
    estimated_cost: float
    actual_cost: float
    iteration_count: int
    execution_status: str
    error: str | None
    trace_id: str
    cursor: int                # index of the next task in ``plan``
    max_iterations: int


def initial_state(*, tenant_id: str, user_id: str, execution_id: str, objective: str, trace_id: str, plan: list[dict],
                  campaign_id: str | None = None, budget_limit: float | None = None, estimated_cost: float = 0.0,
                  max_iterations: int = DEFAULT_MAX_ITERATIONS) -> SalesAgentState:
    state: SalesAgentState = {
        "state_version": STATE_VERSION, "tenant_id": tenant_id, "user_id": user_id, "execution_id": execution_id,
        "campaign_id": campaign_id, "objective": objective, "plan": plan, "active_agent": None, "agent_results": [],
        "evidence": [], "approval_status": "none", "approval_fingerprint": None, "budget_limit": budget_limit,
        "estimated_cost": float(estimated_cost or 0), "actual_cost": 0.0, "iteration_count": 0,
        "execution_status": QUEUED, "error": None, "trace_id": trace_id, "cursor": 0,
        "max_iterations": int(max_iterations),
    }
    validate_state(state)
    return state


def _walk(value: Any, path: str, depth: int = 0) -> None:
    if depth > 8:
        raise StateError(f"State is nested too deeply at {path}.")
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise StateError(f"Binary data is not allowed in state ({path}).")
    if isinstance(value, dict):
        for key, item in value.items():
            if _SECRET_KEY.search(str(key)):
                raise StateError(f"State must not hold credentials ({path}.{key}).")
            _walk(item, f"{path}.{key}", depth + 1)
    elif isinstance(value, (list, tuple)):
        if len(value) > MAX_ITEMS:
            raise StateError(f"Too many items at {path}.")
        for index, item in enumerate(value):
            _walk(item, f"{path}[{index}]", depth + 1)
    elif isinstance(value, str):
        if len(value) > 4000:
            raise StateError(f"Text too long for state at {path}; store a record reference instead.")
        if _SECRET_VALUE.search(value):
            raise StateError(f"State must not hold tokens or signed URLs ({path}).")


def validate_state(state: dict) -> dict:
    """Reject state that is incomplete, from another tenant, or that carries secrets or bulk data."""
    for key in ("tenant_id", "user_id", "execution_id", "trace_id"):
        if not state.get(key) or not isinstance(state[key], str):
            raise StateError(f"State needs {key}.")
    if state.get("execution_status") not in STATUSES:
        raise StateError("Unknown execution status.")
    if state.get("state_version", STATE_VERSION) != STATE_VERSION:
        raise StateError("Unsupported state version.")
    _walk(state, "state")
    return state


def assert_same_tenant(state: dict, tenant_id: str) -> None:
    if state.get("tenant_id") != tenant_id:
        raise StateError("State belongs to another Company.")


def can_move(current: str, new: str) -> bool:
    return new == current or new in TRANSITIONS.get(current, frozenset())


def trim(text: Any, limit: int = MAX_TEXT) -> str:
    return str(text or "")[:limit]
