# ADR-002: LangGraph is the orchestration engine (wraps the existing orchestrator and agents)

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-03-09 (after Phase 1)

## Context

`agents/orchestrator.py` is a working, hand-built supervisor: `plan(state)` is a pure function that turns a
snapshot into `do` / `ask` / `wait` steps; `run(company)` executes `do` steps through `DOERS`, isolating failures
per step; `run_all` is an hourly scheduler job; `enqueue_run` / `enqueue_step` use RQ. Specialist agents are plain
modules that call `complete_json` and write Frappe records. What it lacks: typed contracts, checkpoints,
pause/resume for approvals, iteration limits, cancellation, trace IDs, and a way to run long multi-step media
workflows safely. The blueprint selects LangGraph.

## Decision

Adopt LangGraph as the engine that runs agent workflows, by wrapping, not replacing:

1. A new package (for example `reckon_sales_agent/graph/`) defines a typed state, a supervisor graph and one node
   per specialist. Existing logic is reached through thin adapters: the supervisor node calls
   `orchestrator.plan`; the Research, Content, Engagement and Analytics nodes call existing agent functions. The
   Media node is new.
2. Existing agent modules stay the implementation. A node never re-implements policy: it calls `policy.decide`
   and Frappe services.
3. Typed contracts (Pydantic) are added at node boundaries; internals may stay as they are until touched.
4. A checkpointer persists graph progress, kept separate from business records (ADR-001). The graph thread ID is
   stored on a Frappe Agent Execution record, which also holds `trace_id`, status and Company.
5. Human approval uses graph interrupts; resume is triggered by a Frappe action that rechecks the approval
   fingerprint (ADR-007).
6. Limits: maximum iterations, per-run timeout, cancellation flag checked between nodes, retry policy per node
   class.
7. Incremental migration: the scheduled `orchestrator.run_all` stays until the graph supervisor reaches parity
   for a given lane; a Company can be moved lane by lane behind a setting. Phase 1 adds the dependency, the
   foundation and the CI install.
8. The dependency is pinned. Its licence and its transitive dependencies go through the third-party register
   (Track B) before it is added.

## Alternatives

- Keep the hand-built orchestrator and add checkpointing ourselves. Rejected: we would rebuild interrupts,
  persistence and resume, with long-term maintenance cost.
- Another framework (CrewAI, AutoGen, Temporal). Rejected for now: blueprint decision; Temporal would add a new
  infrastructure service outside the Frappe/RQ stack. Reconsider at the review date if LangGraph checkpointing
  proves unreliable under RQ workers.
- Rewrite agents as graph-native code. Rejected: high risk, no user benefit, loses tested behaviour.

## Consequences

- Positive: resumable workflows, HITL pauses, bounded execution, a clean place for the Media Agent.
- Negative: a new dependency in the worker process; two control-flow models during migration; node-level
  transaction rules must be agreed because existing services commit internally.
- Open technical question for Phase 1: which checkpointer backend (separate MariaDB tables vs Redis) is
  acceptable under RQ and backups. Decide in the contracts document.
- Security: graph state must not hold secrets or customer data; nodes revalidate tenant and permission after each
  resume. The model keeps its "no tools" property: nodes call structured providers, the model does not choose
  arbitrary tools.
- Migration: no data migration; new DocType for executions; feature flag per Company during rollout.

## Implementation note (Phase 1, runtime package)

Checkpointer choice: **a dedicated MariaDB table `__sales_agent_checkpoint`, written through a Company-scoped
`ThreadStore` behind a `PersistentSaver`** (`runtime/checkpointer.py`, Frappe store in `runtime/ports.py`).

- Why not Redis: Frappe's Redis instances are cache/queue stores without a durability or backup promise; a restart or
  eviction would lose a paused approval, which can wait for days. MariaDB is already backed up and survives a worker
  restart.
- Why not a DocType: the table uses Frappe's internal `__` prefix (like `__Auth`), so checkpoints never appear in Desk
  lists, reports, permission queries or tenant list filters, and are not business records (ADR-001). A DocType would
  also have meant lead-owned shared JSON and permission rules for data nobody should browse.
- Why not `langgraph-checkpoint-postgres/sqlite`: another database or file, a new dependency and licence review, and a
  second backup story. `PersistentSaver` subclasses LangGraph's `InMemorySaver` and writes one JSON snapshot per
  thread (no pickle) after each `put` / `put_writes`; a restarted worker builds a new saver and loads the snapshot on
  first use. This relies on three `InMemorySaver` attributes (`storage`, `writes`, `blobs`); a test fails on a
  LangGraph upgrade that changes them, and the review date above is the place to swap in an official saver.
- Isolation: thread id = Agent Execution name; each row stores its Company; load, save and delete refuse another
  Company's thread (`CheckpointAccessDenied`). State holds ids and short summaries only and is validated against
  credentials, signed URLs and bytes (`runtime/state.py`).
- Transactions: checkpoint writes join the worker's transaction; the execution service commits after each graph step
  (nodes never commit), so a rolled-back step also rolls back its checkpoint and resumes from the one before it.
- Lifecycle: finished runs delete their thread; `purge_old_checkpoints` drops threads untouched for 30 days.
  `ensure_checkpoint_table()` creates the table (idempotent; call from `after_migrate`).
- Approval pause uses LangGraph `interrupt`; the resume value carries the approval fingerprint and the gate compares
  it with the fingerprint stored when the step paused, so a stale or forged decision rejects the run.
