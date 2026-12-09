# ADR-003: Frappe RQ is the job entry point

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-03-09

## Context

The app already runs all background work through `frappe.enqueue` (28 call sites) and the Frappe scheduler
(`hooks.py`). `jobs.enqueue_discovery` shows the target pattern for one job type: create a record, set an
`idempotency_key`, enforce a per-Company concurrency limit, `enqueue_after_commit=True`, a deterministic `job_id`
with `deduplicate=True`, plus an hourly `recover_stuck_jobs` sweep. `tests/test_enqueue_contract.py` guards against
swallowed argument names. Gaps: no generic execution record, `orchestrator.run` and `run_step` do not themselves
re-check entitlement, only discovery jobs are recovered, and `run_all` loops over every Company inside one
scheduler tick.

## Decision

Frappe RQ remains the only way graph runs and long jobs start.

1. Every long or agentic job starts as: Frappe validates the request, creates an Agent Execution record (Company,
   user, objective, status, `idempotency_key`, `trace_id`), checks entitlement, permission, kill switch and
   budget estimate, then enqueues with `enqueue_after_commit=True` and a deterministic `job_id`.
2. The worker revalidates before doing anything: the Company still passes `usage.assert_entitled`, the recorded
   user still has permission, the kill switch is off, budget remains. Being queued is never authorisation.
   One shared helper does this and every job entry calls it first.
3. Scheduler hooks only enqueue (one job per Company), never run the work inline. This replaces the serial loop
   in `orchestrator.run_all`.
4. The worker sets `frappe.local.sales_agent_correlation_id` (currently never set) to the trace ID so audit rows
   carry it.
5. Generic recovery: the execution record has a heartbeat; a sweep fails Running executions with no heartbeat and
   re-queues Queued ones, extending the pattern of `recover_stuck_jobs`.
6. Queues: `short` for quick tasks, `long` for agent runs, and a dedicated queue for media jobs when Phase 3
   needs it, so long renders cannot starve the others.
7. The enqueue contract test stays and covers the new entry points.

## Alternatives

- Run LangGraph in its own worker service or Celery. Rejected: second infrastructure, bypasses Frappe's user and
  site context.
- Run graphs inline in web requests. Rejected: timeouts, no recovery.
- Temporal or another workflow service. Rejected for now (see ADR-002).

## Consequences

- Positive: reuses infrastructure the team already operates; one failure-handling model.
- Negative: RQ job timeouts bound a single run; long human waits must not hold a worker (a graph paused for
  approval ends the job and a later resume enqueues a new one).
- Security: authorisation is rechecked at execution time; the job runs as the enqueuing user as Frappe provides,
  and system actions use explicit `ignore_permissions` only with a validated Company.
- Migration: add the execution DocType and the shared revalidation helper; convert `run_all` to per-Company
  enqueue.
