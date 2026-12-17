# Shared contracts (Phase 0, for owner approval)

Status: **proposed**. Frozen once the owner approves; after that only the lead changes this file.
Evidence and reasoning: `audit.md`, ADR-001 to ADR-010. All names below are the contract; internals are free.

Tenant: `tenant_id` in every contract means the Frappe **Company** name (ADR-006). It is resolved on the server from
the session or the stored execution record, never from client input.

## 1. Package layout (new code)

```
reckon_sales_agent/
  contracts/        # Pydantic models only, no Frappe imports (lead-owned)
  runtime/          # LangGraph: state, graph, nodes, checkpointer, execution service   (Lane 1)
  storage/          # Google Drive client, upload, verify, temp workspace, cleanup       (Lane 1)
  providers/media/  # image, video, tts, stt adapters + model registry                   (Lane 2)
  media/            # Media Studio services, skills loader, quality checks               (Lane 2)
skills/             # versioned skill folders (blueprint 7.2)                             (Lane 2)
```

## 2. Agent execution contract (`contracts/agents.py`)

```python
class AgentExecutionInput(BaseModel):
    tenant_id: str                 # Company
    user_id: str
    execution_id: str              # Agent Execution record name
    task_id: str
    campaign_id: str | None = None
    objective: str
    input_data: dict               # validated per-agent sub-model; refs to Frappe records, no secrets
    budget_limit: float | None = None
    approval_required: bool = True
    trace_id: str

class AgentExecutionResult(BaseModel):
    task_id: str
    status: Literal["completed", "needs_approval", "blocked", "failed"]
    output: dict
    evidence: list[EvidenceItem]   # source_url, quote/summary, retrieved_at, verified: bool
    usage: list[UsageRecord]       # see 5
    warnings: list[str]
    requires_approval: bool
    trace_id: str
```

Existing agents are wrapped by an adapter that converts to and from this contract; their modules do not change shape.
Every action a node takes still goes through `agents/policy.py:decide` (ADR-007).

## 3. Graph state (`runtime/state.py`)

`SalesAgentState` (TypedDict) as in blueprint 5.3, with these rules:
- Holds ids and small summaries only: record names, never documents, credentials, tokens, signed URLs or media bytes.
- Fields: `tenant_id, user_id, execution_id, campaign_id, objective, plan, active_agent, agent_results,
  evidence, approval_status, budget_limit, estimated_cost, actual_cost, iteration_count, execution_status, error, trace_id`.
- `execution_status`: `queued, running, waiting_approval, completed, failed, cancelled, timed_out`.
- Limits (config, defaults): `max_iterations=12`, `execution_timeout=1800s`.
- Checkpointer thread id = `execution_id`. Checkpoint storage is separate from Frappe business tables (ADR-002).

## 4. Execution lifecycle (ADR-003)

1. API validates, resolves Company, checks permission, entitlement and budget.
2. Creates **Agent Execution** (Frappe DocType, Lane 1) with `trace_id`, `thread_ref`, status, heartbeat.
3. `frappe.enqueue(..., enqueue_after_commit=True)` with `execution_id` only.
4. Worker calls `revalidate(company, user, action)` first (one shared helper), then runs the graph.
5. Results are written through Frappe services; status and audit rows are updated by Frappe.
6. A recovery sweep resumes or fails executions whose heartbeat is stale.
Nodes must not call `frappe.db.commit()`; the execution service owns transaction boundaries.

## 5. Provider adapter and usage (`contracts/providers.py`, ADR-005)

```python
class ProviderCapability(str, Enum): llm, vision, image, video, tts, stt, search, embedding

class ModelSpec(BaseModel):          # one row of the Model Registry
    provider: str; model: str; display_name: str
    capabilities: list[ProviderCapability]
    input_modalities: list[str]; output_modalities: list[str]
    context_limit: int | None; structured_output: bool
    availability: str; region: str | None
    pricing: list[PriceTier]         # effective-dated
    retention_policy: str; tenant_allowlist: list[str]

class UsageRecord(BaseModel):
    tenant_id: str; execution_id: str | None; job_id: str | None
    provider: str; model: str
    category: Literal["llm_in", "llm_out", "image", "video_sec", "tts_char", "stt_sec", "search", "canva", "drive"]
    quantity: float; unit: str; cost: float; currency: str; at: datetime

class CostEstimate(BaseModel): amount: float; currency: str; basis: str
```

Rules: provider SDKs only inside adapters; adapters raise typed errors (see 8); a fallback to another provider is
explicit, logged, and never crosses a different retention or residency policy without tenant allowance.
Spend flow: `estimate` -> `reserve` (atomic) -> call -> `reconcile` actual -> write `UsageRecord`.
The existing `LLMProvider.complete_json` stays and gets registry-driven selection.

## 6. Drive storage contract (`storage/`, ADR-004, ADR-009)

```python
class StorageService(Protocol):
    def ensure_folder(self, tenant_id: str, purpose: str, campaign_id: str | None) -> DriveRef: ...
    def upload(self, tenant_id: str, local_path: str, folder: DriveRef, idempotency_key: str,
               mime: str, sha256: str) -> DriveFile: ...       # verifies readable + checksum before returning
    def get_reference(self, tenant_id: str, file_id: str) -> DriveFile: ...
    def open_stream(self, tenant_id: str, file_id: str) -> Iterator[bytes]: ...
    def connection_status(self, tenant_id: str) -> Literal["connected", "expired", "revoked", "missing"]: ...
```

- Drive file and folder ids are canonical. Names and paths are display only.
- Temporary files live in a per-job directory under a configured scratch root, are deleted only after verification,
  and are swept after a bounded retention.
- Job states: `QUEUED, GENERATING, TEMPORARY_OUTPUT, QUALITY_CHECK, DRIVE_UPLOAD, DRIVE_VERIFICATION,
  METADATA_COMMIT, TEMPORARY_FILE_CLEANUP, COMPLETED, FAILED`.
- Invariant test (CI): no code path writes generated or reference media to Frappe `File`, a permanent local folder or
  any Reckon-owned bucket.

## 7. DocType ownership

| Owner | DocTypes (all carry a validated `company`) |
|---|---|
| Lane 1 | Agent Execution, Media Storage Connection, Media Drive Folder, Media Processing Job |
| Lane 2 | Media Asset, Media Asset Revision, Media Generation Job, Media Generation Usage, Media Approval, Brand Profile, Model Registry, Canva Design |
| Lead only | Edits to existing DocType JSON, `hooks.py`, `patches.txt`, `pyproject.toml`, `contracts/` |

New tenant DocTypes must pass the CI tenant scoping audit and add negative cross-tenant tests.

## 8. Errors (`contracts/errors.py`)

One base `SalesAgentError(message_for_user, detail, code)`. Subclasses: `PermissionDenied`, `BudgetExceeded`,
`ApprovalRequired`, `ProviderUnavailable`, `ProviderRejected`, `StorageNotConnected`, `StorageUploadFailed`,
`ValidationFailed`, `Cancelled`, `Timeout`. `message_for_user` follows the plain-language rules
(`docs/plain-language-ui.md`); `detail` is for logs and admins and never holds tokens or signed URLs.
Retry only `ProviderUnavailable`, `StorageUploadFailed` (idempotent) and timeouts, with bounded backoff.

## 9. API (open point)

New endpoints use a `api_v1_*` module naming (for example `api_v1_media.py`) with this sequence: authenticate,
resolve Company, validate ownership of every referenced record, estimate, check budget, create the job record,
enqueue, return `{job_id, status, estimated_cost, approval_required, trace_id}`. Existing `api_public.py` and
`api_mcp.py` keep their paths (external consumers). Owner to confirm.

## 10. Event schema

Webhook and internal events carry `{event_id, type, tenant_id, occurred_at, payload_ref}`; consumers are idempotent
on `event_id`, verify signature and timestamp, and reject replays.

## 11. Test requirements per change

Unit tests for pure logic; a negative cross-tenant test per new API and DocType; an idempotency test per retried
operation; the Drive invariant test; `ruff check .` and the unit suite green; bench job green after push.

## 12. Media Studio service (Phase 3, frozen)

Typed in `reckon_sales_agent/contracts/media.py`: `MediaGenerationRequest`, `MediaJobRef`, `MediaAssetView`, and the
`MediaService` Protocol. `MediaGenerationRequest.trace_id` is optional (`str | None`, pattern `^[A-Za-z0-9_.-]{1,64}$`); the graph step passes the execution's trace id so a media job, its usage rows and logs can be followed. Lane A implements it in `reckon_sales_agent/media/service.py` (`build_media_service()`),
together with the model registry, provider adapters (`providers/media/`), skills loader, Media DocTypes and the
generation pipeline (which uses `storage.pipeline.run_drive_stages` with a `commit_metadata` callback that writes the
Media Asset). Lane B builds `api_v1_media.py`, the Media Studio, approval inbox and Drive connection pages, and the
runtime Media Agent node, all against the Protocol (tests use a fake service). Neither lane edits the other's files.
Rules: media is never stored outside Drive; the UI only ever receives `MediaAssetView`; `company` comes from the server
session; spend flow is estimate, reserve, reconcile (section 5); approval is per asset revision.

## 13. Video and voice (Phase 4, frozen)

Typed in `reckon_sales_agent/contracts/video.py`: `Scene`, `Storyboard` (at most 12 scenes, 10 s each, 60 s total),
`VideoRequest`, `VideoJobRef`, and the Protocols `VideoProvider`, `TTSProvider`, `STTProvider`, `VideoService`.
Flow: brief -> storyboard (cheap, text only) -> **person approves the storyboard, which releases scene spend** ->
scenes (retryable one at a time) -> voice -> subtitles -> FFmpeg assembly (isolated subprocess, fixed argument lists,
timeouts, size limits) -> quality checks -> needs_review -> approval -> Drive upload. Lane A owns
`media/video/*`, `providers/video_*`, `providers/tts_*`, `providers/stt_*`, DocTypes and skills; Lane B owns
`api_v1_video.py`, the Video Studio page, and the agent node `generate_video`. Reserved budget is settled or released
for every outcome. Nothing is stored outside Drive; FFmpeg never receives user text on a shell command line.

## 14. Canva (Phase 5, frozen; conditional go, fake client first)

Typed in `reckon_sales_agent/contracts/canva.py`: `CanvaClient` (adapter Protocol), `CanvaService`, `CanvaConnectionView`,
`CanvaDesignView`, `CANVA_SCOPES`. Rules from `canva-gate.md`: explicit only (no sync); "Edit in Canva" uploads the
approved revision from Drive to Canva and stores only the design id (the edit link expires after 30 days, so it is
re-fetched by id and never stored as truth); "Bring back" is an explicit export, downloaded size-capped into the temporary
workspace, verified and uploaded to Drive as a NEW Media Asset Revision (original untouched), then quality checks and
approval. Tokens per Company, encrypted, PKCE plus signed state with one-time nonce, same rules as Drive. Lane A owns
`providers/canva.py`, `providers/canva_fake.py`, `media/canva/*`, the Canva Connection and Canva Design DocTypes;
Lane B owns `api_v1_canva.py`, the Canva buttons and Canva connection card in the Media Studio and Drive connection pages
(new files or minimal marked edits), and tests with a fake service.
