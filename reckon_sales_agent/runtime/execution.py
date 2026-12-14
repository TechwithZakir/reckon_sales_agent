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
from reckon_sales_agent.runtime import guard, views
from reckon_sales_agent.runtime import state as st
from reckon_sales_agent.runtime.checkpointer import PersistentSaver, ThreadStore
from reckon_sales_agent.runtime.graph import build_graph
from reckon_sales_agent.runtime.nodes import (
    ACTIONS,
    MEDIA_ACTIONS,
    ActionSpec,
    Control,
    estimate_plan,
    plan_needs_approval,
    validate_plan,
)
from reckon_sales_agent.runtime.observability import approval_wait_total, log_event
from reckon_sales_agent.runtime.state import trim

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
    def list_runs(self, company: str | None, status: str | None = None, since: float | None = None,
                  limit: int = 50, start: int = 0) -> list[dict]: ...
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
    # Optional (a Checks without it skips the media check): room left in the Company's media budget for ``amount``.
    def media_budget_available(self, company: str, amount: float) -> bool: ...


def revalidate(company: str, user: str, action: str, *, checks: Checks, customer_facing: bool = False,
               spent: float = 0.0, limit: float | None = None, media_amount: float | None = None) -> None:
    """The one re-check every worker (and every node) makes before acting. Raises a typed error; fails closed.

    Order: Company is live, subscription entitles it, the user may do ``action`` in that Company, budget remains
    (the AI quota, and the media budget too when ``media_amount`` is given: a media step is planned), and the kill
    switch is off (for steps that reach customers). Cancelling or rejecting skips the spend checks so a person can
    always stop a run.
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
        check_media = getattr(checks, "media_budget_available", None)
        if media_amount is not None and check_media is not None and not check_media(company, media_amount):
            raise BudgetExceeded("This month's picture and video budget is used up, so the run was stopped.")
    if customer_facing and checks.kill_switch(company):
        raise PermissionDenied("Outreach is paused by the Company's kill switch.", detail="kill switch")


def _record_view(rec: dict) -> dict:
    """What the API may return: the steps and their state, no plan inputs, no pending decision internals."""
    return views.detail_view(rec)


def _media_estimate(plan: list[dict]) -> float:
    return round(sum(ACTIONS[t["action"]].estimate for t in plan if t["action"] in MEDIA_ACTIONS), 4)


class ExecutionService:
    def __init__(self, repo: ExecutionRepo, checks: Checks, enqueue: Callable[[str, str], None], store: ThreadStore,
                 *, now: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
                 max_iterations: int = st.DEFAULT_MAX_ITERATIONS, timeout: int = st.DEFAULT_TIMEOUT_SECONDS,
                 runners: dict | None = None, bind: Callable[[dict, str], dict] | None = None,
                 claims: guard.ClaimStore | None = None):
        self.repo, self.checks, self._enqueue, self.store = repo, checks, enqueue, store
        self.bind, self.claims = bind, claims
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
        media_estimate = _media_estimate(plan)
        if media_estimate:  # a media step is planned: the media budget must have room, not just the AI quota
            revalidate(company, user, "create", checks=self.checks, media_amount=media_estimate)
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
        waited = max(self.now() - (rec["approval_expires"] - APPROVAL_TTL_SECONDS), 0.0) if rec.get("approval_expires") else 0.0
        summary = views.parse_summary(rec.get("summary"))
        summary["approval_wait_seconds"] = round(approval_wait_total(summary) + waited, 2)
        log_event("approval_wait", trace_id=rec["trace_id"], execution_id=execution_id, tenant_id=company,
                  phase="decided", waited_seconds=round(waited, 2), approved=bool(approve))
        self.repo.update(execution_id, pending_decision=json.dumps({"approved": bool(approve), "fingerprint": fingerprint,
                                                                    "decided_by": user}),
                         decided_by=user, run_count=int(rec.get("run_count", 0)) + 1, summary=json.dumps(summary))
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

    def preview(self, company: str, user: str, spec: dict) -> dict:
        """Turn a plain campaign objective into the ordered plan the Supervisor would run, without starting anything."""
        from reckon_sales_agent.runtime.planner import CampaignObjective, build_plan, plan_stages

        revalidate(company, user, "view", checks=self.checks)
        try:
            plan = build_plan(CampaignObjective(**(spec or {})))
        except ValueError as exc:
            raise ValidationFailed(str(exc)) from None
        except Exception:  # pydantic's ValidationError: say which field in plain words
            raise ValidationFailed("The objective is incomplete or has a wrong detail. Check what you entered.") from None
        return {"plan": [{"action": t["action"], "agent": t["agent"], "needs_approval": bool(t["requires_review"]),
                          "label": views.STEP_LABELS.get(t["action"], t["action"])} for t in plan],
                "stages": plan_stages(plan), "estimated_cost": estimate_plan(plan).amount,
                "approval_required": plan_needs_approval(plan), "tasks": plan}

    def create_from_objective(self, company: str, user: str, spec: dict, *, budget_limit: float | None = None,
                              idempotency_key: str | None = None) -> dict:
        """Supervisor entry: objective in, plan built, run created and queued (every customer-facing step still waits)."""
        preview = self.preview(company, user, spec)
        tasks = [{k: t[k] for k in ("action", "input_data", "requires_review")} for t in preview["tasks"]]
        return self.create(company, user, str(spec.get("objective") or ""), tasks, campaign_id=spec.get("campaign_id"),
                           budget_limit=budget_limit, idempotency_key=idempotency_key)

    def list(self, company: str, user: str, status: str | None = None, limit: int = 50, start: int = 0) -> dict:
        """The Company's runs, newest first. Same permission as ``get`` (anyone who may view runs)."""
        revalidate(company, user, "view", checks=self.checks)
        wanted = st.STATUS_LABELS_TO_STATE.get(status, status) if status else None
        if wanted is not None and wanted not in st.STATUSES:
            raise ValidationFailed("Choose a status from the list.")
        limit = max(1, min(int(limit or 50), 200))
        rows = self.repo.list_runs(company, status=wanted, limit=limit, start=max(int(start or 0), 0))
        return {"items": [views.summary_view(r) for r in rows], "count": len(rows), "start": int(start or 0)}

    def retry(self, company: str, user: str, execution_id: str) -> dict:
        """Start a new run for the steps a failed or timed-out run did not finish. Repeating the click returns the
        same new run (idempotency key), and nothing customer-facing is skipped: those steps wait for approval again."""
        rec = self._owned(company, execution_id)
        revalidate(company, user, "create", checks=self.checks)
        if rec["status"] not in (st.FAILED, st.TIMED_OUT):
            raise ValidationFailed("Only a run that failed or ran out of time can be tried again.")
        start = views.first_incomplete(rec["plan"], rec.get("summary"))
        remaining = [{k: t[k] for k in ("action", "input_data", "requires_review") if k in t} for t in rec["plan"][start:]]
        if not remaining:
            raise ValidationFailed("There is nothing left to run.")
        out = self.create(company, user, rec["objective"], remaining, campaign_id=rec.get("campaign_id"),
                          budget_limit=rec.get("budget_limit"), idempotency_key=f"retry:{execution_id}")
        out["retried_from"] = execution_id
        return out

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

        def check(state: dict, spec: ActionSpec) -> None:
            media = (spec.estimate or 0.01) if spec.media else None  # a media step needs room in the media budget
            revalidate(company, user, "run", checks=self.checks, customer_facing=spec.customer_facing,
                       spent=state.get("actual_cost", 0), limit=state.get("budget_limit"), media_amount=media)

        def heartbeat() -> None:
            if saver is not None:
                saver.flush()  # progress so far is durable before the next step starts
            self.repo.update(name, heartbeat=self.now())
            self.repo.commit()

        return Control(tenant_id=company, cancelled=lambda: bool((self.repo.get(name) or {}).get("cancel_requested")),
                       deadline=started + self.timeout, now=self.now, sleep=self.sleep, guard=check,
                       kill_switch=lambda: self.checks.kill_switch(company), heartbeat=heartbeat,
                       runners=self.runners, **self._extras())

    def _extras(self) -> dict:
        extras: dict = {}
        if self.bind is not None:
            extras["bind"] = self.bind
        if self.claims is not None:
            claims = self.claims
            extras.update(
                claim=lambda tenant, step, ref, owner: guard.claim_step(tenant, step, ref, owner, store=claims),
                claim_done=lambda tenant, step, ref, owner: guard.complete_step(tenant, step, ref, owner, store=claims),
                claim_release=lambda tenant, step, ref: guard.release_step(tenant, step, ref, store=claims))
        return extras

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
        log_event("checkpoint_recovered" if snapshot is not None else "graph_started", trace_id=rec["trace_id"],
                  execution_id=name, tenant_id=rec["company"], run_count=int(rec.get("run_count") or 0),
                  resumed_after_approval=bool(decision))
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
                  "summary": json.dumps({
                      "tasks": [{"task": r.get("task_id"), "status": r.get("status"),
                                 "note": trim((r.get("warnings") or [""])[0], 200)}
                                for r in values.get("agent_results", [])],
                      "approval_wait_seconds": approval_wait_total(rec.get("summary"))}),
                  "pending_decision": None}
        if final.next:  # paused at the approval gate
            fields.update(approval_action=rec["plan"][values["cursor"]]["action"],
                          approval_fingerprint=values.get("approval_fingerprint"),
                          approval_expires=self.now() + APPROVAL_TTL_SECONDS)
            self.repo.update(name, **fields)
            self._move(self.repo.get(name), st.WAITING_APPROVAL)
            self.repo.commit()
            log_event("approval_wait", trace_id=rec["trace_id"], execution_id=name, tenant_id=rec["company"],
                      phase="started", action=fields["approval_action"])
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
        started = rec.get("started_epoch") or rec.get("heartbeat") or self.now()
        log_event("graph_failed" if status in (st.FAILED, st.TIMED_OUT) else "graph_finished",
                  trace_id=rec.get("trace_id", ""), execution_id=rec["name"], tenant_id=rec.get("company"),
                  status=status, duration_seconds=round(max(self.now() - started, 0), 2),
                  cost=float(rec.get("actual_cost") or 0), error=(error or "")[:200] if status != st.COMPLETED else "")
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
