# Target architecture

Status: proposed for owner approval (Phase 0). Decisions behind it: `adr/ADR-001` to `ADR-010`. Baseline facts:
`audit.md`. Missing pieces: `gap-analysis.md`.

## Principles

1. Frappe is the system of record. Every business record, approval, usage row and audit entry lives in Frappe.
2. LangGraph runs agents; it holds no business records and no secrets. It wraps what already works.
3. The tenant is the Frappe `Company`. No new tenant model. Every job, graph run and provider call carries a
   Company and re-checks it.
4. Customer media persists only in the customer's Google Drive. Frappe keeps metadata and Drive IDs.
5. Provider SDKs stay behind adapters. Cost is estimated, reserved and reconciled.
6. A person decides anything that reaches the outside world or spends significant money.

## Current architecture (today)

```mermaid
flowchart TB
    U[User in Frappe Desk / CRM] --> API[Whitelisted API api_*.py]
    EXT[Webhooks: Meta, Brevo, Twilio, telephony] --> API
    API --> TEN[Tenant layer: reckon_saas_platform tenant_security + crm_tenancy + desk_guard]
    TEN --> SVC[Services: discovery, research, qualification, campaigns, automation]
    SCH[Frappe scheduler hooks.py] --> ORCH[agents/orchestrator.py plan + run]
    API --> RQ[frappe.enqueue, Redis RQ]
    RQ --> SVC
    ORCH --> AG[Agent modules: Research, Content, Engagement, Analytics, Governance]
    AG --> POL[agents/policy.py + approvals.py]
    AG --> LLM[providers/factory.py -> llm.py: Claude, OpenAI, local]
    SVC --> CONN[connectors + providers/router.py: search, places, channels]
    AG --> DB[(Frappe MariaDB: 46 Sales DocTypes + CRM)]
    SVC --> DB
    AG --> USE[usage.py: quota ledger, activity log]
```

## Target architecture

```mermaid
flowchart TB
    U[User / Customer] --> UI[Frappe Desk UI: existing studios + Media Studio, Approval Inbox, Drive, Usage]
    UI --> API[Frappe API layer]
    API --> TEN[Tenant and permission layer: Company model, unchanged]
    TEN --> BIZ[Frappe business services]

    BIZ --> EXEC[(Agent Execution record: Company, user, trace ID, thread ref, status)]
    BIZ --> RQ[Frappe RQ job: revalidate Company, user, entitlement, budget, kill switch]
    RQ --> LG[LangGraph runtime: supervisor graph]

    LG --> SUP[Supervisor node wraps orchestrator.plan]
    SUP --> RES[Research node: existing research agents]
    SUP --> CON[Content node: existing content agents]
    SUP --> MED[Media node: new]
    SUP --> ENG[Engagement node: existing]
    SUP --> ANA[Analytics node: existing]

    RES --> PA[Provider adapters + model registry]
    CON --> PA
    MED --> PA
    PA --> LLMS[LLM, search, image, video, TTS, STT]
    PA --> COST[Usage: estimate, reserve, reconcile]

    LG --> CK[(Checkpointer: separate from business records)]
    RES & CON & MED & ENG & ANA -->|results via Frappe services only| BIZ
    BIZ --> POL[Policy + approvals: policy.py, approvals.py]
    BIZ --> DB[(Frappe MariaDB)]

    MED --> TMP[Temporary workspace: bounded, cleaned]
    TMP --> DRV[Drive service: upload, verify, checksum]
    DRV --> GD[Customer Google Drive]
    API --> CANVA[Canva Connect: optional, explicit export]
    CANVA --> DRV
```

## Components and ownership

| Component | Owns | Does not own |
|---|---|---|
| Frappe app (this repo) | Business records, tenant context, permissions, approvals, usage, audit, execution records, media metadata, provider config | Agent control flow |
| LangGraph runtime (new package, ADR-002) | Graph control flow, in-run state, checkpoints, retries, interrupts | Business records, secrets, permissions |
| Frappe RQ (ADR-003) | Job scheduling, queues, timeouts | Authorisation (jobs revalidate) |
| Provider adapters and model registry (ADR-005) | External AI calls, capability and price metadata, routing, fallback logging | Credentials storage format (Password fields stay) |
| Tenant layer (ADR-006) | Company isolation | n/a, existing code unchanged |
| Policy and approvals (ADR-007) | Allow / needs approval / defer / block; approval fingerprints | |
| Drive service (ADR-004) | Persistent customer media, Drive IDs, upload verification | Media metadata truth (Frappe) |
| Temporary workspace (ADR-009) | Short-lived processing files | Anything permanent |
| Canva (ADR-008) | Optional editing; explicit export | Source of truth for an asset |

## Run lifecycle (target)

1. User or scheduler calls a Frappe API. Frappe resolves the Company from the session (never from the request),
   checks entitlement (`usage.assert_entitled`), permission, kill switch and budget estimate.
2. Frappe inserts an Agent Execution record (Company, user, objective, status `Queued`, `idempotency_key`,
   `trace_id`) and enqueues a Frappe RQ job with `enqueue_after_commit=True`, deduplicated by job ID.
3. The worker revalidates everything from the record (Company still entitled, user still permitted, kill switch
   off, budget available) before starting. A queued job is never trusted.
4. LangGraph runs. Nodes call existing agent functions and Frappe services; they pass Frappe record names, not
   customer data. The checkpointer persists graph progress under a thread ID stored on the execution record.
5. A node that needs a person calls `policy.decide`. If the outcome is `needs_approval` the graph interrupts and
   the execution record becomes `Waiting for approval`. A person approves in Frappe; an approval fingerprint is
   stored; a Frappe action resumes the graph, which rechecks the fingerprint.
6. Results are written through Frappe services (with `company` set and tenant validation), usage is reconciled,
   audit entries carry the trace ID, the execution record is closed.
7. Media nodes write to the temporary workspace, then the Drive service uploads and verifies, Frappe commits the
   metadata, and only then the temporary file is removed.

## Boundaries and contracts to freeze (lead, `contracts.md`)

- Agent input/output: Pydantic models; `tenant_id` in the blueprint maps to the Frappe Company name.
- Graph state: references only (record names, Drive IDs), no tokens, no raw customer data, no media bytes.
- Provider adapter interface and registry fields; usage estimate/reserve/reconcile calls.
- Drive storage contract: ID-canonical, idempotent upload, verification, cleanup states.
- DocType ownership per workstream; errors and retry classes; transaction boundary per node (existing services
  call `frappe.db.commit()`, so a node is the unit of commit).

## Deployment shape

Single multi-tenant Frappe site (as today). LangGraph and its checkpointer run inside Frappe RQ workers (queue
`long`, possibly a dedicated queue for media). FFmpeg runs as an isolated subprocess or container invoked by the
worker (ADR-009). Redis and MariaDB are shared infrastructure already in use.

## What does not change

Existing agents, policy matrix, approval fingerprints, tenant hooks, Desk pages, connectors, CI jobs and the
scheduler stay. The scheduled `orchestrator.run_all` keeps working until the graph supervisor reaches parity;
migration is incremental (ADR-002).
