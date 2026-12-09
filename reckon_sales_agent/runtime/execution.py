"""Execution service: the lifecycle in contracts.md section 4 (ADR-003).

    API: validate -> estimate -> budget -> create Agent Execution -> frappe.enqueue(enqueue_after_commit=True)
    Worker: revalidate(company, user, action) first -> run the graph from its checkpoint -> write status back
    Sweep: stale heartbeat -> resume from checkpoint (bounded) or fail

``ExecutionService`` talks to Frappe only through three ports (``repo``, ``checks``, ``enqueue``), so every rule here
is unit-tested with fakes. ``runtime/ports.py`` provides the Frappe implementations. The service owns transaction
boundaries (``repo.commit``); graph nodes never commit.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from langgraph.types import Command

from reckon_sales_agent.contracts import (
    BudgetExceeded,
    PermissionDenied,
    SalesAgentError,
    ValidationFailed,
)
from reckon_sales_agent.runtime import state as st
from reckon_sales_agent.runtime.checkpointer import PersistentSaver, ThreadStore
from reckon_sales_agent.runtime.graph import build_graph
from reckon_sales_agent.runtime.nodes import (
    ActionSpec,
    Control,
    estimate_plan,
    plan_needs_approval,
    validate_plan,
)

HEARTBEAT_STALE_SECONDS = 300
QUEUED_STALE_SECONDS = 600
MAX_RECOVERIES = 3
APPROVAL_TTL_SECONDS = 72 * 3600
CHECKPOINT_RETENTION_DAYS = 30


class ExecutionRepo(Protocol):
    def create(self, fields: dict) -> str: ...
    def get(self, execution_id: str) -> dict | None: ...
    def update(self, execution_id: str, **fields: Any) -> None: ...
    def find_by_key(self, company: str, key: str) -> str | None: ...
    def list_running_stale(self, heartbeat_before: float) -> list[dict]: ...
    def list_queued_stale(self, created_before: float) -> list[dict]: ...
    def list_waiting_expired(self, now: float) -> list[dict]: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def reconnect(self) -> None: ...
    def log_error(self, title: str, execution_id: str) -> None: ...


class Checks(Protocol):
    def company_active(self, company: str) -> bool: ...
    def entitled(self, company: str) -> bool: ...
    def user_can(self, company: str, user: str, action: str) -> bool: ...
    def budget_available(self, company: str) -> bool: ...
    def kill_switch(self, company: str) -> bool: ...


def revalidate(company: str, user: str, action: str, *, checks: Checks, customer_facing: bool = False,
               spent: float = 0.0, limit: float | None = None) -> None:
    """The one re-check every worker (and every node) makes before acting. Raises a typed error; fails closed.

    Order: Company is live, subscription entitles it, the user may do ``action`` in that Company, budget remains,
    and the kill switch is off (for steps that reach customers). Cancelling or rejecting skips the spend checks so a
    person can always stop a run.
    """
    if not company or not user:
        raise PermissionDenied("This run has no Company or user.")
    if not checks.company_active(company):
        raise PermissionDenied("This Company is not active, so the run was stopped.", detail="company inactive")
    if action not in ("cancel", "reject") and not checks.entitled(company):
        raise PermissionDenied("The Sales Agent subscription is not active, so the run was stopped.",
                               detail="not entitled")
    if not checks.user_can(company, user, action):
        raise PermissionDenied("You no longer have permission to do this.", detail=f"{user} cannot {action}")
    if action in ("create", "run", "approve"):
        if limit is not None and spent > limit:
            raise BudgetExceeded("This run reached its spending limit and was stopped.")
        if not checks.budget_available(company):
            raise BudgetExceeded("The monthly AI limit is used up, so the run was stopped.")
    if customer_facing and checks.kill_switch(company):
        raise PermissionDenied("Outreach is paused by the Company's kill switch.", detail="kill switch")


def _record_view(rec: dict) -> dict:
    """What the API may return: no plan inputs, no pending decision internals."""
    keys = ("name", "company", "status", "trace_id", "objective", "iteration_count", "estimated_cost", "actual_cost",
            "error_summary", "approval_action", "approval_fingerprint", "approval_expires", "summary", "campaign_id")
    return {k: rec.get(k) for k in keys}


class ExecutionService:
    def __init__(self, repo: ExecutionRepo, checks: Checks, enqueue: Callable[[str, str], None], store: ThreadStore,
                 *, now: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
                 max_iterations: int = st.DEFAULT_MAX_ITERATIONS, timeout: int = st.DEFAULT_TIMEOUT_SECONDS,
                 runners: dict | None = None):
        self.repo, self.checks, self._enqueue, self.store = repo, checks, enqueue, store
        self.now, self.sleep = now, sleep
        self.max_iterations, self.timeout = max_iterations, timeout
        self.runners = runners or {}

    # ------------------------------------------------------------------ API side (request transaction)

    def create(self, company: str, user: str, objective: str, tasks: list[dict], *, campaign_id: str | None = None,
               budget_limit: float | None = None, idempotency_key: str | None = None) -> dict:
        """validate -> estimate -> budget -> create -> enqueue. The Company comes from the server, never the client."""
        if not (objective or "").strip():
            raise ValidationFailed("Say what you want the agents to do.")
        try:
            plan = validate_plan(tasks)
        except ValueError as exc:
            raise ValidationFailed(str(exc)) from None
        revalidate(company, user, "create", checks=self.checks)
        estimate = estimate_plan(plan)
        if budget_limit is not None and estimate.amount > float(budget_limit):
            raise BudgetExceeded("The estimated cost is above the spending limit you set.")
        if idempotency_key:
            existing = self.repo.find_by_key(company, idempotency_key)
            if existing:
                return self._created(self.repo.get(existing))
        trace_id = uuid.uuid4().hex
        initial = st.initial_state(tenant_id=company, user_id=user, execution_id="pending", objective=objective[:500],
                                   trace_id=trace_id, plan=plan, campaign_id=campaign_id, budget_limit=budget_limit,
                                   estimated_cost=estimate.amount, max_iterations=self.max_iterations)
        del initial  # validated only: rejects secrets and bulk data in the plan before anything is stored
        name = self.repo.create({
            "company": company, "user": user, "objective": objective[:500], "plan": plan, "status": st.QUEUED,
            "trace_id": trace_id, "campaign_id": campaign_id, "budget_limit": budget_limit,
            "estimated_cost": estimate.amount, "idempotency_key": idempotency_key, "run_count": 0})
        self.repo.update(name, thread_ref=name)
        self._enqueue(name, "run")
        return self._created(self.repo.get(name), plan)

    def _created(self, rec: dict, plan: list[dict] | None = None) -> dict:
        return {"execution_id": rec["name"], "status": rec["status"], "estimated_cost": rec.get("estimated_cost", 0),
                "approval_required": plan_needs_approval(plan or rec["plan"]), "trace_id": rec["trace_id"]}

    def get(self, company: str, user: str, execution_id: str) -> dict:
        rec = self._owned(company, execution_id)
        revalidate(company, user, "view", checks=self.checks)
        return _record_view(rec)

    def resume(self, company: str, user: str, execution_id: str, *, approve: bool, fingerprint: str) -> dict:
        """A person decides a paused step. Their permission and Company are re-checked here and again in the worker."""
        rec = self._owned(company, execution_id)
        if rec["status"] != st.WAITING_APPROVAL:
            raise ValidationFailed("This run is not waiting for a decision.")
        revalidate(company, user, "approve" if approve else "reject", checks=self.checks,
                   customer_facing=False)
        if rec.get("approval_expires") and self.now() >= rec["approval_expires"]:
            self._finish(rec, st.TIMED_OUT, "The approval request expired, so the run was stopped.")
            raise ValidationFailed("This approval request expired.")
        if fingerprint != rec.get("approval_fingerprint"):
            raise ValidationFailed("What you saw has changed. Open the request again before deciding.")
        self._move(rec, st.QUEUED)
        self.repo.update(execution_id, pending_decision=json.dumps({"approved": bool(approve), "fingerprint": fingerprint}),
                         decided_by=user, run_count=int(rec.get("run_count", 0)) + 1)
        self._enqueue(execution_id, "resume")
        return {"execution_id": execution_id, "status": st.QUEUED, "trace_id": rec["trace_id"]}

    def cancel(self, company: str, user: str, execution_id: str) -> dict:
        rec = self._owned(company, execution_id)
        revalidate(company, user, "cancel", checks=self.checks)
        if rec["status"] in st.TERMINAL:
            return {"execution_id": execution_id, "status": rec["status"], "trace_id": rec["trace_id"]}
        self.repo.update(execution_id, cancel_requested=1)
        if rec["status"] in (st.QUEUED, st.WAITING_APPROVAL):  # nothing is running: end it now
            self._finish(rec, st.CANCELLED, "Cancelled by a person.")
            return {"execution_id": execution_id, "status": st.CANCELLED, "trace_id": rec["trace_id"]}
        return {"execution_id": execution_id, "status": st.RUNNING, "trace_id": rec["trace_id"]}  # worker stops at next step

    def _owned(self, company: str, execution_id: str) -> dict:
        rec = self.repo.get(execution_id)
        if not rec or rec["company"] != company:  # same answer for "missing" and "someone else's"
            raise PermissionDenied("You do not have access to that run.", detail=f"{execution_id} not in {company}")
        return rec

    # ------------------------------------------------------------------ worker side

    def execute(self, execution_id: str) -> str:
        """Worker entry for a new run, a resume after approval, and a recovery. Idempotent for duplicate jobs."""
        rec = self.repo.get(execution_id)
        if not rec:
            return "missing"
        if rec["status"] in st.TERMINAL or rec["status"] == st.WAITING_APPROVAL:
            return "skipped"
        if rec["status"] == st.RUNNING and rec.get("heartbeat") and self.now() - rec["heartbeat"] < HEARTBEAT_STALE_SECONDS:
            return "skipped"  # another worker is on it
        company, user = rec["company"], rec["user"]
        decision = rec.get("pending_decision") or None
        if isinstance(decision, str):
            decision = json.loads(decision)
        try:
            revalidate(company, user, "run", checks=self.checks, spent=rec.get("actual_cost") or 0,
                       limit=rec.get("budget_limit"))
            if decision:  # the approver must still be allowed to approve
                revalidate(company, rec.get("decided_by") or "", "approve" if decision.get("approved") else "reject",
                           checks=self.checks)
        except SalesAgentError as exc:
            self._finish(rec, st.FAILED, exc.message_for_user)
            return "stopped"
        try:
            return self._drive(rec, decision)
        except Exception:
            self._fail_safely(rec, execution_id)
            return "failed"

    def _fail_safely(self, rec: dict, execution_id: str) -> None:
        """Mark the run failed even when the database connection is already broken (for example after MySQL error
        2014 or 2013): reconnect first, so the row never stays "Running" because the rollback itself failed."""
        for attempt in (1, 2):
            try:
                try:
                    self.repo.rollback()
                except Exception:
                    self.repo.reconnect()
                if attempt == 1:
                    self.repo.log_error("Sales Agent execution failed", execution_id)
                current = self.repo.get(execution_id) or rec
                self._finish(current, st.FAILED, "The run stopped because of an unexpected problem.")
                return
            except Exception:
                try:
                    self.repo.reconnect()
                except Exception:
                    pass

    def _control(self, rec: dict, saver: PersistentSaver | None = None) -> Control:
        company, user, name = rec["company"], rec["user"], rec["name"]
        started = rec.get("started_epoch") or self.now()

        def guard(state: dict, spec: ActionSpec) -> None:
            revalidate(company, user, "run", checks=self.checks, customer_facing=spec.customer_facing,
                       spent=state.get("actual_cost", 0), limit=state.get("budget_limit"))

        def heartbeat() -> None:
            if saver is not None:
                saver.flush()  # progress so far is durable before the next step starts
            self.repo.update(name, heartbeat=self.now())
            self.repo.commit()

        return Control(tenant_id=company, cancelled=lambda: bool((self.repo.get(name) or {}).get("cancel_requested")),
                       deadline=started + self.timeout, now=self.now, sleep=self.sleep, guard=guard,
                       kill_switch=lambda: self.checks.kill_switch(company), heartbeat=heartbeat,
                       runners=self.runners)

    def _drive(self, rec: dict, decision: dict | None) -> str:
        name = rec["name"]
        saver = PersistentSaver(rec["company"], self.store)
        graph = build_graph(self._control(rec, saver), saver)
        config = {"configurable": {"thread_id": rec["thread_ref"]}, "recursion_limit": 100}
        if rec["status"] != st.RUNNING:
            self._move(rec, st.RUNNING)
        self.repo.update(name, heartbeat=self.now(), started_epoch=rec.get("started_epoch") or self.now())
        self.repo.commit()
        saver.hydrate(rec["thread_ref"])  # all store reads happen here, on the thread that owns the DB connection
        snapshot = graph.get_state(config) if saver.has_checkpoint(rec["thread_ref"]) else None
        if snapshot is None:
            payload: Any = st.initial_state(
                tenant_id=rec["company"], user_id=rec["user"], execution_id=name, objective=rec["objective"],
                trace_id=rec["trace_id"], plan=rec["plan"], campaign_id=rec.get("campaign_id"),
                budget_limit=rec.get("budget_limit"), estimated_cost=rec.get("estimated_cost") or 0,
                max_iterations=self.max_iterations)
        else:
            st.assert_same_tenant(snapshot.values, rec["company"])
            payload = Command(resume=decision) if (decision and snapshot.next) else None
        try:
            for _ in graph.stream(payload, config, stream_mode="updates"):  # one update per node: heartbeat + commit
                saver.flush()
                self.repo.update(name, heartbeat=self.now())
                self.repo.commit()
        finally:
            try:
                saver.flush()  # background checkpoint writes are done once the stream ends or fails
            except Exception:
                pass  # the connection may be dead; the failure handler reconnects
        self.repo.commit()
        final = graph.get_state(config)
        values = final.values
        st.validate_state(values)
        fields = {"iteration_count": values.get("iteration_count", 0), "actual_cost": values.get("actual_cost", 0),
                  "summary": json.dumps([{"task": r.get("task_id"), "status": r.get("status")}
                                         for r in values.get("agent_results", [])]),
                  "pending_decision": None}
        if final.next:  # paused at the approval gate
            fields.update(approval_action=rec["plan"][values["cursor"]]["action"],
                          approval_fingerprint=values.get("approval_fingerprint"),
                          approval_expires=self.now() + APPROVAL_TTL_SECONDS)
            self.repo.update(name, **fields)
            self._move(self.repo.get(name), st.WAITING_APPROVAL)
            self.repo.commit()
            return "waiting_approval"
        self.repo.update(name, **fields)
        self._finish(self.repo.get(name), values.get("execution_status", st.FAILED), values.get("error"),
                     final_state=True)
        return values.get("execution_status", st.FAILED)

    # ------------------------------------------------------------------ recovery sweep (scheduler, every few minutes)

    def recovery_sweep(self) -> dict:
        """Resume or fail executions that stopped heartbeating; expire old approvals. Safe to run twice."""
        out = {"resumed": 0, "failed": 0, "expired": 0, "requeued": 0}
        for rec in self.repo.list_running_stale(self.now() - HEARTBEAT_STALE_SECONDS):
            if int(rec.get("run_count", 0)) >= MAX_RECOVERIES:
                self._finish(rec, st.FAILED, "The worker stopped and the run could not be recovered.")
                out["failed"] += 1
                continue
            self._move(rec, st.QUEUED)
            self.repo.update(rec["name"], run_count=int(rec.get("run_count", 0)) + 1)
            self._enqueue(rec["name"], "run")  # the worker revalidates, then continues from the last checkpoint
            self.repo.commit()
            out["resumed"] += 1
        for rec in self.repo.list_queued_stale(self.now() - QUEUED_STALE_SECONDS):
            self.repo.update(rec["name"], run_count=int(rec.get("run_count", 0)) + 1)
            self._enqueue(rec["name"], "run")
            self.repo.commit()
            out["requeued"] += 1
        for rec in self.repo.list_waiting_expired(self.now()):
            self._finish(rec, st.TIMED_OUT, "The approval request expired, so the run was stopped.")
            out["expired"] += 1
        return out

    # ------------------------------------------------------------------ helpers

    def _move(self, rec: dict, new: str) -> None:
        if not st.can_move(rec["status"], new):
            raise ValidationFailed(f"A run cannot go from {rec['status']} to {new}.")
        self.repo.update(rec["name"], status=new)
        rec["status"] = new

    def _finish(self, rec: dict, status: str, error: str | None, final_state: bool = False) -> None:
        if rec["status"] not in st.TERMINAL:
            if status not in st.TERMINAL:
                status = st.FAILED
            self._move(rec, status)
        self.repo.update(rec["name"], error_summary=(error or "")[:500] if status != st.COMPLETED else "",
                         finished_epoch=self.now())
        self.repo.commit()  # the final status is durable before any cleanup can fail
        try:  # checkpoints are only needed while a run can still continue
            PersistentSaver(rec["company"], self.store).delete_thread(rec["thread_ref"])
            self.repo.commit()
        except Exception:  # cleanup only: the retention purge removes leftovers
            pass


# --------------------------------------------------------------------------- Frappe job entry points (enqueued)


def run_execution(execution_id: str) -> None:
    """RQ job: ``frappe.enqueue("reckon_sales_agent.runtime.execution.run_execution", execution_id=...)``."""
    from reckon_sales_agent.runtime.ports import default_service

    default_service().execute(execution_id)


def sweep() -> None:
    """Scheduler job (the lead registers it in hooks.py): recover stale executions."""
    from reckon_sales_agent.runtime.ports import default_service

    default_service().recovery_sweep()
