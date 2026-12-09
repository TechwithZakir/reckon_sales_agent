# Backlog: epics RSA-EPIC-01 to RSA-EPIC-12

Source: blueprint `docs/Extended_SalesAgent.docx`, sections 18 (roadmap), 19 (first ten days) and 20 (epics and issues).
Progress is recorded in `CHECKLIST.md`, not here. This file is the issue list the two developer sessions pick from.

Status: **draft from Track B**. Owned-file paths are proposals; the lead confirms them when `contracts.md` is frozen, and
any path that collides with `audit.md` / `gap-analysis.md` findings is corrected there first.

## How to read this file

- **Lanes.** Two developer sessions work in parallel on disjoint files.
  - **Lane 1:** agent runtime, Google Drive, security (plus research, content, engagement, analytics backends).
  - **Lane 2:** Media Studio, UI, video and voice, Canva.
  - **Lead:** lead-owned files and contracts (`hooks.py`, shared DocType JSON, `pyproject.toml`, `patches.txt`, CI, ADRs). A
    lane issue that needs one of these lists it under "Lead edit"; the lead applies it. Nobody else edits those files.
- **IDs.** `RSA-<epic><nn>`, for example `RSA-201` is epic 02, issue 1.
- **Risk** (blueprint 12.3). Low: docs, isolated tests, UI text. Medium: provider adapters, isolated agent workflow. High:
  OAuth, permissions, billing, tenant isolation, migrations, sending or publishing; owner sign-off plus QA/security review
  before push to `main`. Critical: production secrets, destructive operations, deployment; explicit human approval each time.
- **Reviewer** column in each issue replaces the PR reviewer: who reads the pushed commit and CI. The owner pushes to `main`;
  there is no PR flow, so "review" is a read of the commit plus a green CI run.
- **Common acceptance (every issue).** `ruff check .` clean; `python -m unittest discover -s tests` passes; JSON valid; CI
  green on the pushed commit; tenant isolation, permissions and approvals unchanged or tested; docs updated; changed files,
  migration needs and security implications reported.
- **Common non-goals.** No permanent customer media outside the customer's Drive; no provider SDK outside an adapter; no new
  tenant model; no production data or secrets; no edit of another lane's files.
- **Phases** (blueprint 18): 0 audit and baseline; 1 LangGraph; 2 Drive; 3 Media Studio MVP; 4 video and voice; 5 Canva and
  publishing; 6 QA, security and release.

## Phase and lane overview

| Epic | Name | Phase | Lane |
| --- | --- | --- | --- |
| RSA-EPIC-01 | Foundation | 0 | Lead |
| RSA-EPIC-02 | Agent Runtime | 1 | 1 |
| RSA-EPIC-03 | Research | 1 | 1 |
| RSA-EPIC-04 | Content | 1, 3 | 1 |
| RSA-EPIC-05 | Media Studio | 3 | 2 |
| RSA-EPIC-06 | Google Drive | 2 | 1 |
| RSA-EPIC-07 | Video and Voice | 4 | 2 |
| RSA-EPIC-08 | Canva | 5 | 2 |
| RSA-EPIC-09 | Engagement | 1, 5 | 1 (UI parts Lane 2) |
| RSA-EPIC-10 | Analytics | 1, 3 | 1 (UI parts Lane 2) |
| RSA-EPIC-11 | Security | 1 to 6 | 1 |
| RSA-EPIC-12 | DevOps | 0, 6 | Lead |

Suggested order: Phase 0 (EPIC-01) then in parallel Lane 1 EPIC-02 and 06, Lane 2 EPIC-05 foundations (registry, skills,
brand profile) against frozen contracts. Do not start large parallel refactoring before Phase 0 is complete.

---

## RSA-EPIC-01 Foundation (Phase 0, Lead)

### RSA-101 Repository audit
- **Objective:** Record what exists, without inventing capability: DocTypes, agents, providers, jobs, APIs, permissions, tenancy, media storage, frontend, tests, deployment.
- **Scope:** `docs/architecture/audit.md`; risk register; technical-debt list; migration plan.
- **Non-goals:** Code changes; refactors.
- **Dependencies:** none.
- **Acceptance:** Every claim cites a file; the Frappe version, tenant model (`crm_tenancy`/`tenant.py`), job entry points and current media handling are stated; risks are ranked.
- **Owned files:** `docs/architecture/audit.md` (Track A).
- **Tests:** none (docs); links and paths verified by reading.
- **Risk:** Low. **Lane:** Lead. **Reviewer:** owner.

### RSA-102 Gap analysis and target architecture
- **Objective:** Compare blueprint to repo and draw the target architecture.
- **Scope:** `gap-analysis.md`, `architecture.md` with diagram; what is reused (orchestrator, agents, providers, policy, usage) and what is new.
- **Non-goals:** Implementation.
- **Dependencies:** RSA-101.
- **Acceptance:** Each blueprint section is marked present, partial or absent with evidence; the diagram matches ADR-001 to ADR-004.
- **Owned files:** `docs/architecture/gap-analysis.md`, `docs/architecture/architecture.md` (Track A).
- **Tests:** none (docs).
- **Risk:** Low. **Lane:** Lead. **Reviewer:** owner.

### RSA-103 Architecture decision records ADR-001 to ADR-010
- **Objective:** Record the high-impact decisions before implementing them.
- **Scope:** ADR-001 Frappe system of record; 002 LangGraph; 003 Frappe RQ; 004 Drive-only media; 005 provider adapter and model registry; 006 tenant isolation (existing Company model); 007 approval and execution policy; 008 Canva strategy; 009 temporary media; 010 governance and release. Each: context, decision, alternatives, consequences, security, migration, review date.
- **Non-goals:** Reversing decisions already made.
- **Dependencies:** RSA-101, RSA-102.
- **Acceptance:** Ten ADRs exist, consistent with each other and the standing decisions in `CHECKLIST.md`.
- **Owned files:** `docs/architecture/adr/*` (Track A, then Lead).
- **Tests:** none (docs).
- **Risk:** Low. **Lane:** Lead. **Reviewer:** owner.

### RSA-104 Frozen shared contracts
- **Objective:** Publish the contracts parallel work depends on, so no agent redesigns them.
- **Scope:** `docs/architecture/contracts.md`: DocType ownership; service interfaces; graph state schema; agent input/output contracts; event schemas; API contracts; provider adapter interface; Drive storage contract; error standards; test requirements.
- **Non-goals:** Implementing any contract.
- **Dependencies:** RSA-102, RSA-103.
- **Acceptance:** Every Phase 1 to 3 issue below can name its contract section; the owner approves (gate in `CHECKLIST.md`).
- **Owned files:** `docs/architecture/contracts.md`.
- **Tests:** none (docs).
- **Risk:** Medium (a wrong contract multiplies rework). **Lane:** Lead. **Reviewer:** owner.

### RSA-105 Governance scaffolding
- **Objective:** `CLAUDE.md`, `.claude/agents/*`, PR template, CODEOWNERS, source register, notices, skills scaffold.
- **Scope:** Files from Track B.
- **Non-goals:** Enforcing branch protection (the owner pushes to `main`).
- **Dependencies:** none.
- **Acceptance:** Files exist; rules match blueprint 11.6 adapted to push-to-main; lead-owned files are listed.
- **Owned files:** `CLAUDE.md`, `.claude/agents/`, `.github/pull_request_template.md`, `.github/CODEOWNERS`, `THIRD_PARTY_*.md`, `skills/`.
- **Tests:** none (docs/config).
- **Risk:** Low. **Lane:** Lead. **Reviewer:** owner.

### RSA-106 Backlog and issue hygiene
- **Objective:** Keep this backlog current as audit findings land.
- **Scope:** Update issues, owned files and dependencies after the audit and contract freeze; split anything over about 3 days.
- **Non-goals:** Estimating dates (blueprint effort figures are planning assumptions: 63 to 94 person-days).
- **Dependencies:** RSA-101 to RSA-104.
- **Acceptance:** No two Lane issues list the same owned file.
- **Owned files:** `docs/architecture/backlog.md`.
- **Tests:** a path-overlap check by reading.
- **Risk:** Low. **Lane:** Lead. **Reviewer:** owner.

---

## RSA-EPIC-02 Agent Runtime (Phase 1, Lane 1)

Acceptance for the epic: a workflow can execute, pause, resume and recover without bypassing Frappe business rules.

### RSA-201 LangGraph dependency and package skeleton
- **Objective:** Add LangGraph and an agent-runtime package that CI can import.
- **Scope:** Package skeleton under `reckon_sales_agent/agents/runtime/` (or the path the contract names); import smoke test; CI installs the dependency.
- **Non-goals:** Any graph logic.
- **Dependencies:** RSA-104.
- **Acceptance:** `import` works on Python 3.10 to 3.12 in the unit job; no change to existing agent behaviour.
- **Owned files:** `reckon_sales_agent/agents/runtime/__init__.py`, `tests/test_runtime_import.py`. **Lead edit:** `pyproject.toml`, `.github/workflows/ci.yml`.
- **Tests:** import and version test.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-202 Typed graph state and agent contracts
- **Objective:** Pydantic models for graph state and each agent's input and output.
- **Scope:** State (IDs and references, no secrets or large payloads), step records, errors, versioning; per-agent request/response models.
- **Non-goals:** Node implementations.
- **Dependencies:** RSA-104, RSA-201.
- **Acceptance:** Invalid state is rejected; a state round-trips through serialisation; no field can hold a credential.
- **Owned files:** `reckon_sales_agent/agents/runtime/state.py`, `.../contracts.py`, `tests/test_runtime_state.py`.
- **Tests:** schema validation, serialisation, version migration.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-203 Supervisor graph
- **Objective:** A supervisor that routes a request to the right agent nodes with an iteration limit.
- **Scope:** Graph definition, routing, limits, trace ID; Frappe stays the source of business data.
- **Non-goals:** New agent logic; media nodes beyond a stub.
- **Dependencies:** RSA-202.
- **Acceptance:** Given a request, the graph runs the expected node sequence and stops at the limit; every step carries the Company and user.
- **Owned files:** `reckon_sales_agent/agents/runtime/supervisor.py`, `.../graph.py`, `tests/test_runtime_supervisor.py`.
- **Tests:** routing, limit, unknown-agent, no cross-Company state.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-204 Adapt existing agents as graph nodes
- **Objective:** Call Research, Content, Engagement and Analytics through nodes that wrap the existing agent modules.
- **Scope:** Node wrappers around `agents/*_agent.py` and `agents/orchestrator.py`; map their outputs to the contracts.
- **Non-goals:** Rewriting the agents; changing their behaviour or tests.
- **Dependencies:** RSA-202, RSA-203.
- **Acceptance:** Existing agent tests stay green; each node validates input and output against its contract; approvals and policy checks (`agents/policy.py`) still apply.
- **Owned files:** `reckon_sales_agent/agents/runtime/nodes/*.py`, `tests/test_runtime_nodes.py`.
- **Tests:** per-node contract tests with fakes; policy-denied path.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-205 Media Agent node (stub)
- **Objective:** A Media Agent node with the final contract and a stub implementation until Phase 3.
- **Scope:** Node, contract, "not enabled" result.
- **Non-goals:** Generation.
- **Dependencies:** RSA-202, RSA-203.
- **Acceptance:** The supervisor can route to it; the stub returns a typed "not available" result, never an exception.
- **Owned files:** `reckon_sales_agent/agents/runtime/nodes/media.py`, `tests/test_runtime_media_stub.py`.
- **Tests:** routing and stub result.
- **Risk:** Low. **Lane:** 1. **Reviewer:** lead.

### RSA-206 Checkpointing and recovery
- **Objective:** Persist graph checkpoints, separate from Frappe business records, and recover after a restart.
- **Scope:** Checkpointer, thread ID mapping, retention and cleanup of old checkpoints.
- **Non-goals:** Storing business data or media in checkpoints.
- **Dependencies:** RSA-202.
- **Acceptance:** A run interrupted mid-graph resumes from its last checkpoint; checkpoints hold references only; one Company cannot load another's thread.
- **Owned files:** `reckon_sales_agent/agents/runtime/checkpoint.py`, `tests/test_runtime_checkpoint.py`. **Lead edit:** hook or scheduler entry, shared DocType JSON if a table is needed.
- **Tests:** restart recovery, cross-Company thread denied, retention.
- **Risk:** High (tenant isolation, migration). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-207 Human approval pause and resume
- **Objective:** A graph pauses at an approval gate and resumes only after an authorised human decision.
- **Scope:** Pause node, approval request record, resume path, expiry; integrate with `agents/approvals.py`.
- **Non-goals:** The approval inbox UI (RSA-506).
- **Dependencies:** RSA-206, ADR-007.
- **Acceptance:** Nothing customer-facing runs before approval; a rejected or expired request ends the run; the approver's permission and Company are re-checked at resume.
- **Owned files:** `reckon_sales_agent/agents/runtime/approval.py`, `tests/test_runtime_approval.py`.
- **Tests:** approve, reject, expire, wrong-user, wrong-Company.
- **Risk:** High (approval, permissions). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-208 Frappe RQ execution and worker revalidation
- **Objective:** Start runs through Frappe RQ and re-check everything in the worker.
- **Scope:** Enqueue wrapper, worker entry, re-validation of user, permission, Company, subscription, budget and kill switch before costly or customer-facing steps; timeout, cancel, retry policy.
- **Non-goals:** A second queue system.
- **Dependencies:** RSA-203, RSA-206.
- **Acceptance:** A queued job whose user lost permission, whose Company is suspended, or whose budget is exhausted stops safely and records why; duplicates are idempotent.
- **Owned files:** `reckon_sales_agent/agents/runtime/jobs.py`, `tests/test_runtime_jobs.py`. **Lead edit:** `hooks.py` if a scheduler job is needed.
- **Tests:** revalidation matrix, cancel, retry, duplicate enqueue.
- **Risk:** High (permissions, tenant isolation). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-209 Agent execution record
- **Objective:** A Frappe DocType that records each run (thread, trace ID, status, steps, cost summary).
- **Scope:** DocType, controller, Company scope, list view data for the UI.
- **Non-goals:** Storing prompts with customer personal data beyond policy.
- **Dependencies:** RSA-202, RSA-104 (ownership).
- **Acceptance:** Scoped to Company; passes the CI tenant audit; links to the checkpoint thread.
- **Owned files:** new DocType folder `reckon_sales_agent/reckon_sales_agent/doctype/sales_agent_run/`, `tests/test_runtime_run_record.py`. **Lead edit:** `patches.txt` if a patch is needed.
- **Tests:** scope, permissions, status transitions.
- **Risk:** High (new tenant DocType, migration). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-210 Runtime end-to-end acceptance
- **Objective:** Prove execute, pause, resume, recover with fakes.
- **Scope:** An integration test and a bench smoke addition.
- **Non-goals:** Live provider calls.
- **Dependencies:** RSA-204 to RSA-209.
- **Acceptance:** The Phase 1 gate in `CHECKLIST.md` can be ticked with evidence from a run.
- **Owned files:** `tests/test_runtime_e2e.py`. **Lead edit:** `reckon_sales_agent/ci_smoke.py`.
- **Tests:** the test itself plus the bench smoke.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead plus QA/security.

---

## RSA-EPIC-03 Research (Phase 1, Lane 1)

### RSA-301 Research tools and evidence model
- **Objective:** Expose existing research (website fetch, extraction, evidence) as typed tools the Research node uses.
- **Scope:** Tool interfaces over `research/` and `connectors/`; every fact carries source, excerpt and retrieval time.
- **Non-goals:** New lead sources.
- **Dependencies:** RSA-202.
- **Acceptance:** A fact without a supporting excerpt is dropped; the SSRF-safe fetcher is the only fetch path.
- **Owned files:** `reckon_sales_agent/agents/runtime/tools_research.py`, `tests/test_research_tools.py`.
- **Tests:** evidence required, SSRF rejection, robots respected.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-302 Lead scoring contract
- **Objective:** Expose deterministic versioned scoring (`score-v1`) and manager overrides through the node.
- **Scope:** Wrapper and contract; no scoring changes.
- **Non-goals:** A new scoring model.
- **Dependencies:** RSA-301.
- **Acceptance:** Scores are identical to the existing function for the same input; overrides survive re-scoring.
- **Owned files:** `reckon_sales_agent/agents/runtime/tools_scoring.py`, `tests/test_scoring_contract.py`.
- **Tests:** parity with `qualification/`.
- **Risk:** Low. **Lane:** 1. **Reviewer:** lead.

### RSA-303 Prompt-injection controls for research
- **Objective:** Web and document content is data, never instructions.
- **Scope:** Content wrapping and stripping, instruction-looking text flagged, tool permissions unaffected by content.
- **Non-goals:** Full classifier.
- **Dependencies:** RSA-301.
- **Acceptance:** Fixture pages that say "ignore previous instructions" or ask for an email send change no output beyond the extracted facts.
- **Owned files:** `reckon_sales_agent/agents/runtime/untrusted.py`, `tests/test_untrusted_content.py`.
- **Tests:** injection fixtures.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** QA/security.

---

## RSA-EPIC-04 Content (Phases 1 and 3, Lane 1)

### RSA-401 Brand voice profile
- **Objective:** A per-Company brand voice and guidelines the Content Agent and Media Studio read.
- **Scope:** Extend the existing business profile (`sales_business_profile`) or a new DocType as the contract decides; tone, vocabulary, do and don't.
- **Non-goals:** Brand asset storage (those are Drive references).
- **Dependencies:** RSA-104.
- **Acceptance:** Company-scoped; editable in plain language; used by the Content node.
- **Owned files:** controller and tests for the profile DocType assigned by the contract; `tests/test_brand_voice.py`. **Lead edit:** shared DocType JSON.
- **Tests:** scope, defaults, validation.
- **Risk:** Medium (DocType change). **Lane:** 1. **Reviewer:** lead.

### RSA-402 Copywriting and content calendar skills
- **Objective:** Versioned content skills for copy and a calendar.
- **Scope:** `skills/content/` skills in the format of `skills/README.md`; original text only unless a register entry exists.
- **Non-goals:** Copying third-party skill text.
- **Dependencies:** RSA-401.
- **Acceptance:** Each skill has schemas, examples and quality criteria; the loader rejects a skill missing them.
- **Owned files:** `skills/content/*`, skill loader tests `tests/test_skill_loader.py`.
- **Tests:** loader validation, example runs with a fake model.
- **Risk:** Low. **Lane:** 1. **Reviewer:** lead.

### RSA-403 Content node wiring
- **Objective:** Content Agent node uses brand voice and skills, and outputs drafts that wait for approval.
- **Scope:** Wiring, draft status, no auto-publish.
- **Non-goals:** Publishing (RSA-803, RSA-806).
- **Dependencies:** RSA-204, RSA-401, RSA-402.
- **Acceptance:** A draft is created in Frappe in a pending state; nothing is sent.
- **Owned files:** `reckon_sales_agent/agents/runtime/nodes/content.py`, `tests/test_content_node.py`.
- **Tests:** draft state, approval required, language handling.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

---

## RSA-EPIC-05 Media Studio (Phase 3, Lane 2)

Acceptance for the epic: a user can generate, review, approve and retrieve campaign images through Drive.

### RSA-501 Model and provider registry with routing
- **Objective:** A registry of models and capabilities, a routing policy and explicit fallback.
- **Scope:** Registry data model, routing function (pure), records of which model ran; extends `providers/router.py` / `routing.py` rather than replacing them.
- **Non-goals:** A specific image vendor.
- **Dependencies:** RSA-104, ADR-005.
- **Acceptance:** Routing is deterministic and tested; a fallback is explicit and logged; a Company can be restricted to allowed providers.
- **Owned files:** `reckon_sales_agent/providers/registry.py`, `tests/test_model_registry.py`. **Lead edit:** shared settings DocType JSON if fields are needed.
- **Tests:** routing matrix, fallback, restriction.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-502 Image provider adapter (first provider)
- **Objective:** One image provider behind the adapter interface; the vendor is chosen by the owner before this starts.
- **Scope:** Adapter, error mapping to typed errors, cost metadata.
- **Non-goals:** More than one provider.
- **Dependencies:** RSA-501, owner choice of provider.
- **Acceptance:** The SDK is imported only in the adapter; a fake adapter drives all tests; secrets read from settings only.
- **Owned files:** `reckon_sales_agent/providers/image_<vendor>.py`, `tests/test_image_adapter.py`. **Lead edit:** `pyproject.toml` if an SDK is added.
- **Tests:** error mapping, timeout, cost fields (mocked HTTP).
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-503 Skill registry and loader
- **Objective:** Load, validate and version skills from `skills/`.
- **Scope:** Loader and validator for the format in `skills/README.md`; version pinning in a run.
- **Non-goals:** Writing all skills.
- **Dependencies:** RSA-104.
- **Acceptance:** A skill missing a section fails validation; a run records the skill version used.
- **Owned files:** `reckon_sales_agent/media/skills.py`, `tests/test_media_skills.py`. Shared with RSA-402: whoever lands first owns the loader; the other imports it.
- **Tests:** validation, version pinning.
- **Risk:** Low. **Lane:** 2. **Reviewer:** lead.

### RSA-504 Media DocTypes: jobs, usage, approvals
- **Objective:** Media Generation Job, Media Generation Usage and Media Approval DocTypes (assets, revisions and storage ones belong to RSA-603).
- **Scope:** DocTypes, controllers, Company scope, status model.
- **Non-goals:** Asset and Drive folder DocTypes.
- **Dependencies:** RSA-104 (ownership), RSA-603.
- **Acceptance:** Scoped; pass the tenant audit; approval is required before an asset becomes "approved".
- **Owned files:** new DocType folders `media_generation_job`, `media_generation_usage`, `media_approval`; tests. **Lead edit:** `patches.txt`.
- **Tests:** scope, status transitions, permissions.
- **Risk:** High (new tenant DocTypes, migration). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-505 Brand profile and reference assets
- **Objective:** Pick brand and reference assets (Drive references) for a generation.
- **Scope:** Brand profile for media (colours, logo reference, do/don't), reference selection by Drive file ID.
- **Non-goals:** Uploading assets to Reckon storage.
- **Dependencies:** RSA-401, RSA-603.
- **Acceptance:** References resolve only within the Company's Drive; untrusted reference content is not treated as instructions.
- **Owned files:** `reckon_sales_agent/media/brand.py`, `tests/test_media_brand.py`.
- **Tests:** foreign-Company reference denied, untrusted content.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-506 Image generation service with budget control
- **Objective:** Generate an image: estimate, reserve, call, reconcile, store through Drive.
- **Scope:** Service, temporary workspace use, Drive upload via the Drive service, usage record, budget and kill-switch checks.
- **Non-goals:** Variations, carousels.
- **Dependencies:** RSA-502, RSA-504, RSA-603, RSA-604, RSA-1003.
- **Acceptance:** With a fake provider and fake Drive, an image ends as a Drive file ID plus metadata; no local copy remains; exhausted budget blocks the call.
- **Owned files:** `reckon_sales_agent/media/generate.py`, `tests/test_media_generate.py`.
- **Tests:** happy path, budget exhausted, provider error, cleanup on failure.
- **Risk:** High (spend, storage). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-507 Image variations and carousel planning
- **Objective:** Variations of an approved image, and a carousel plan (slide copy and image prompts).
- **Scope:** Services and skills (`image-variation`, `carousel-planner`).
- **Non-goals:** Video.
- **Dependencies:** RSA-506, RSA-503.
- **Acceptance:** Each variation is a new revision, never an overwrite; a carousel plan is reviewable before generation spend.
- **Owned files:** `reckon_sales_agent/media/variations.py`, `.../carousel.py`, `skills/media/image-variation/`, `skills/media/carousel-planner/`, tests.
- **Tests:** revision creation, plan validation, spend preview.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-508 Quality and brand compliance checks
- **Objective:** Automated checks before approval.
- **Scope:** `creative-quality-checker` and `brand-compliance-checker` skills, rules (size, format, banned claims), result stored on the revision.
- **Non-goals:** Replacing human approval.
- **Dependencies:** RSA-505, RSA-506.
- **Acceptance:** A failing check blocks approval submission and says why in plain words.
- **Owned files:** `reckon_sales_agent/media/quality.py`, matching skills, tests.
- **Tests:** pass, fail, edge sizes.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-509 Media Studio UI
- **Objective:** The Desk page where a person writes a brief, picks references, sees results and sends for approval.
- **Scope:** Studio page, results gallery (thumbnails from Drive references), status, cost shown plainly, Help entry; follows `docs/plain-language-ui.md`.
- **Non-goals:** Video and Canva screens.
- **Dependencies:** RSA-506, RSA-508.
- **Acceptance:** Works at phone width and by keyboard; no provider names up front; JS passes `node --check`.
- **Owned files:** media studio page folder and JS under `reckon_sales_agent/public/` (assigned by the contract); `e2e/tests/media-studio.spec.js`. **Lead edit:** `hooks.py` page registration, sidebar entry.
- **Tests:** e2e (run if a bench is available; otherwise state not run), wiring unit test.
- **Risk:** Low to Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-510 Approval inbox
- **Objective:** One place to approve or reject generated assets and drafts.
- **Scope:** Inbox page, approve/reject with reason, preview, history.
- **Non-goals:** Publishing.
- **Dependencies:** RSA-207, RSA-504, RSA-509.
- **Acceptance:** Only users with permission see and act on their Company's items; a decision resumes the paused run.
- **Owned files:** approval inbox page and JS; tests. **Lead edit:** `hooks.py`.
- **Tests:** permission and Company tests, decision recorded.
- **Risk:** High (approval, permissions). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-511 Media usage tracking
- **Objective:** Per-Company media cost and quota records, reconciled to provider reports.
- **Scope:** Usage records per job, monthly totals, reconciliation job, plain usage summary.
- **Non-goals:** Billing changes.
- **Dependencies:** RSA-504, RSA-1003.
- **Acceptance:** Estimate versus actual shown; totals match the sum of jobs.
- **Owned files:** `reckon_sales_agent/media/usage_media.py`, tests. **Lead edit:** `hooks.py` scheduler entry.
- **Tests:** totals, reconciliation drift.
- **Risk:** High (cost, billing-adjacent). **Lane:** 2. **Reviewer:** lead plus QA/security.

---

## RSA-EPIC-06 Google Drive (Phase 2, Lane 1)

Acceptance for the epic: customer media is persisted only in the customer's authorised Drive.

### RSA-601 Drive OAuth connection per Company
- **Objective:** A Company connects its own Google Drive.
- **Scope:** OAuth flow, minimum scope, encrypted token storage, reconnect and revoke handling, connection status in plain words.
- **Non-goals:** Shared Reckon Drive; service accounts holding customer media.
- **Dependencies:** RSA-104, ADR-004.
- **Acceptance:** Tokens are never in logs or responses; a revoked token flips the connection to "needs reconnect" and blocks uploads safely.
- **Owned files:** `reckon_sales_agent/storage/drive_oauth.py`, `tests/test_drive_oauth.py`. **Lead edit:** `hooks.py`, `pyproject.toml` if a Google client library is added.
- **Tests:** state parameter, token refresh, revoke, no-secret-leak.
- **Risk:** High (OAuth, credentials). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-602 Root folder selection and folder management
- **Objective:** Choose a tenant root folder and create the standard folder structure inside it.
- **Scope:** Folder picker data, folder creation with idempotency, structure per blueprint 8.3.
- **Non-goals:** Moving customer files around.
- **Dependencies:** RSA-601.
- **Acceptance:** Folders are created only under the chosen root; re-running creates no duplicates.
- **Owned files:** `reckon_sales_agent/storage/drive_folders.py`, `tests/test_drive_folders.py`.
- **Tests:** idempotency, wrong-root rejected.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-603 Media metadata DocTypes
- **Objective:** Media Storage Connection, Media Drive Folder, Media Asset, Media Asset Revision, Media Processing Job.
- **Scope:** DocTypes storing Drive file IDs and metadata only; Company scope; revision model that never overwrites.
- **Non-goals:** Generation job, usage and approval DocTypes (RSA-504, Lane 2).
- **Dependencies:** RSA-104 (ownership).
- **Acceptance:** No field holds media content; pass the tenant audit; revision numbers are monotonic.
- **Owned files:** new DocType folders for the five DocTypes; tests. **Lead edit:** `patches.txt`.
- **Tests:** scope, revisions, no-media-field check.
- **Risk:** High (new tenant DocTypes, migration). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-604 Upload service with verification
- **Objective:** Upload a temporary file to the Company's Drive, verify it, then allow cleanup.
- **Scope:** Idempotency key, resumable upload for large files, size and checksum verification, typed errors.
- **Non-goals:** Generation.
- **Dependencies:** RSA-601, RSA-602, RSA-603.
- **Acceptance:** The temporary file is deletable only after verification; a retry after a partial failure creates one Drive file.
- **Owned files:** `reckon_sales_agent/storage/drive_upload.py`, `tests/test_drive_upload.py`.
- **Tests:** idempotent retry, checksum mismatch, quota error, fake Drive.
- **Risk:** High (storage invariant). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-605 Download and reference service
- **Objective:** Resolve a Drive file ID for the app (thumbnail, short-lived link, download to temp).
- **Scope:** Tenant ownership check, no permanent copy, signed or proxied access that never exposes tokens to the browser.
- **Non-goals:** Caching media in Reckon storage.
- **Dependencies:** RSA-603.
- **Acceptance:** Another Company's file ID is refused; downloads go to the bounded temp workspace only.
- **Owned files:** `reckon_sales_agent/storage/drive_reference.py`, `tests/test_drive_reference.py`.
- **Tests:** foreign file ID, temp-only, expired link.
- **Risk:** High (tenant isolation). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-606 Temporary workspace and cleanup worker
- **Objective:** A bounded temp area with lifetimes, plus a worker that removes leftovers.
- **Scope:** Workspace allocator, size and age limits, cleanup job, orphan reconciliation against Drive and DocTypes.
- **Non-goals:** Long-term retention.
- **Dependencies:** RSA-604.
- **Acceptance:** Files from failed jobs are removed within the limit; nothing outside the workspace is touched.
- **Owned files:** `reckon_sales_agent/storage/workspace.py`, `.../cleanup.py`, `tests/test_workspace_cleanup.py`. **Lead edit:** `hooks.py` scheduler entry.
- **Tests:** age and size limits, path traversal refusal, failure injection.
- **Risk:** High (deletes files). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-607 Storage invariant tests
- **Objective:** Executable proof that no customer media lands in Frappe `File`, local disk beyond the workspace, or Reckon storage.
- **Scope:** Tests plus a repo check that fails on `File` inserts or storage SDK imports in media code.
- **Non-goals:** Production monitoring (RSA-1205).
- **Dependencies:** RSA-604, RSA-606.
- **Acceptance:** Tests fail if a code path writes media to a forbidden store.
- **Owned files:** `tests/test_storage_invariants.py`.
- **Tests:** the invariants themselves.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** QA/security.

### RSA-608 Drive failure recovery
- **Objective:** Handle revoked auth, quota, rate limit, deleted folder and network failure without data loss.
- **Scope:** Retry with backoff, plain user states, a repair action to reselect a root folder.
- **Non-goals:** Recovering files a customer deleted.
- **Dependencies:** RSA-604.
- **Acceptance:** Each failure produces a recoverable state and a plain message; a job is never marked complete without a verified Drive file.
- **Owned files:** `reckon_sales_agent/storage/drive_errors.py`, `tests/test_drive_recovery.py`.
- **Tests:** failure injection per case.
- **Risk:** High. **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-609 Drive connection screen
- **Objective:** Plain-language screen to connect, check and fix the Drive connection.
- **Scope:** Connect, choose folder, status, reconnect; follows `docs/plain-language-ui.md`.
- **Non-goals:** Backend logic.
- **Dependencies:** RSA-601, RSA-602.
- **Acceptance:** Works at phone width; no tokens or raw errors shown.
- **Owned files:** Drive settings page and JS; `e2e/tests/drive-connection.spec.js`. **Lead edit:** `hooks.py`, sidebar entry.
- **Tests:** wiring test, e2e where possible.
- **Risk:** Medium. **Lane:** 2 (UI). **Reviewer:** lead.

---

## RSA-EPIC-07 Video and Voice (Phase 4, Lane 2)

### RSA-701 Storyboard creator
- **Objective:** Turn a brief into a scene-by-scene storyboard.
- **Scope:** `storyboard-creator` skill, storyboard contract, review step before spend.
- **Non-goals:** Generating video.
- **Dependencies:** RSA-503, RSA-505.
- **Acceptance:** A storyboard is typed, bounded in length and cost, and approved before scene generation.
- **Owned files:** `reckon_sales_agent/media/video/storyboard.py`, `skills/media/storyboard-creator/`, tests.
- **Tests:** schema, length limits, fake model.
- **Risk:** Low. **Lane:** 2. **Reviewer:** lead.

### RSA-702 Video provider adapter and scene generation
- **Objective:** Generate scenes through one video provider adapter.
- **Scope:** Adapter, scene job, per-scene cost estimate, reserve and reconcile.
- **Non-goals:** A second provider.
- **Dependencies:** RSA-501, RSA-701, owner choice of provider.
- **Acceptance:** SDK only in the adapter; each scene result is stored via the Drive service; failed scenes can be retried alone.
- **Owned files:** `reckon_sales_agent/providers/video_<vendor>.py`, `reckon_sales_agent/media/video/scenes.py`, tests. **Lead edit:** `pyproject.toml` if needed.
- **Tests:** retry one scene, budget block, fake provider.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-703 FFmpeg assembly pipeline
- **Objective:** Assemble scenes, audio and subtitles into a final video.
- **Scope:** Isolated subprocess, fixed argument lists, time and size limits, temp workspace cleanup.
- **Non-goals:** An editor UI.
- **Dependencies:** RSA-606, RSA-702.
- **Acceptance:** No user text reaches a shell; a hung process is killed; output is uploaded and verified before cleanup.
- **Owned files:** `reckon_sales_agent/media/video/ffmpeg.py`, tests.
- **Tests:** argument construction, timeout kill, injection strings, cleanup.
- **Risk:** High (process execution on shared servers). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-704 Text-to-speech voiceover
- **Objective:** Generate voiceover for a script.
- **Scope:** `voiceover-writer` skill, TTS adapter, language support including Bangla where the provider offers it.
- **Non-goals:** Voice cloning.
- **Dependencies:** RSA-501, RSA-604.
- **Acceptance:** Audio is stored via Drive; cost is reconciled; unsupported language fails with a plain message.
- **Owned files:** `reckon_sales_agent/providers/tts_<vendor>.py`, `reckon_sales_agent/media/video/voice.py`, skill folder, tests.
- **Tests:** fake adapter, language fallback, budget block.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-705 Speech-to-text and subtitles
- **Objective:** Transcribe audio and produce subtitles.
- **Scope:** STT adapter, `subtitle-generator` skill, subtitle format output (SRT/VTT).
- **Non-goals:** Live transcription.
- **Dependencies:** RSA-501, RSA-703.
- **Acceptance:** Subtitle timing validates; transcripts of customer calls are not retained beyond policy.
- **Owned files:** `reckon_sales_agent/providers/stt_<vendor>.py`, `reckon_sales_agent/media/video/subtitles.py`, tests.
- **Tests:** timing validation, retention rule, fake adapter.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-706 Video quality checks
- **Objective:** Automated checks (duration, resolution, audio levels, scene coverage, brand rules).
- **Scope:** Checks and plain result messages stored on the revision.
- **Non-goals:** Replacing human approval.
- **Dependencies:** RSA-508, RSA-703.
- **Acceptance:** A failed check blocks approval submission.
- **Owned files:** `reckon_sales_agent/media/video/quality.py`, tests.
- **Tests:** pass, fail, boundary values.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-707 Video cost reconciliation
- **Objective:** Reconcile estimated and actual cost per scene, voice and render.
- **Scope:** Per-job cost breakdown, drift report, budget release on failure.
- **Non-goals:** Customer invoicing.
- **Dependencies:** RSA-511, RSA-702.
- **Acceptance:** Reserved budget is released or settled for every job outcome.
- **Owned files:** `reckon_sales_agent/media/video/cost.py`, tests.
- **Tests:** settle, release on failure, drift.
- **Risk:** High (cost accounting). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-708 Video and voice UI
- **Objective:** Storyboard review, scene results, voice and subtitle options and approval in Desk.
- **Scope:** Screens in plain language with cost shown; Help entry.
- **Non-goals:** A timeline editor.
- **Dependencies:** RSA-509, RSA-701 to RSA-706.
- **Acceptance:** A person can create, review and approve a short video; phone width and keyboard work.
- **Owned files:** video studio page and JS; `e2e/tests/video-studio.spec.js`. **Lead edit:** `hooks.py`.
- **Tests:** wiring, e2e where possible.
- **Risk:** Low to Medium. **Lane:** 2. **Reviewer:** lead.

---

## RSA-EPIC-08 Canva (Phase 5, Lane 2)

### RSA-801 Canva development gate
- **Objective:** Validate the Canva Connect API before building.
- **Scope:** Written findings on eligibility, OAuth flow and scopes, design creation, editor URL, export formats, export/import behaviour, commercial and account restrictions, rate limits.
- **Non-goals:** Production integration.
- **Dependencies:** ADR-008.
- **Acceptance:** The findings state go or no-go; later issues proceed only on go.
- **Owned files:** `docs/architecture/canva-gate.md`.
- **Tests:** none (research); results recorded with dates.
- **Risk:** Low. **Lane:** 2. **Reviewer:** owner.

### RSA-802 Canva OAuth and client adapter
- **Objective:** Connect a Company's Canva account.
- **Scope:** OAuth with minimum scopes, encrypted tokens, revoke handling, rate-limit aware client in an adapter.
- **Non-goals:** Design features.
- **Dependencies:** RSA-801 (go).
- **Acceptance:** Tokens never leave the server; revoked state is handled.
- **Owned files:** `reckon_sales_agent/providers/canva.py`, `reckon_sales_agent/media/canva/oauth.py`, tests. **Lead edit:** `hooks.py`.
- **Tests:** token handling, revoke, fake client.
- **Risk:** High (OAuth). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-803 Editable designs and references
- **Objective:** Create or open an editable Canva design from an approved draft and store the references.
- **Scope:** Design creation, Frappe stores design ID and editor URL only.
- **Non-goals:** Syncing edits automatically.
- **Dependencies:** RSA-802.
- **Acceptance:** The reference is Company-scoped; opening requires permission.
- **Owned files:** `reckon_sales_agent/media/canva/designs.py`, design reference DocType folder, tests. **Lead edit:** `patches.txt`.
- **Tests:** scope, reference storage, fake client.
- **Risk:** Medium. **Lane:** 2. **Reviewer:** lead.

### RSA-804 Explicit export and import into Drive
- **Objective:** A user exports the final design, which is uploaded to Drive as a new revision.
- **Scope:** Export request, download to temp, Drive upload and verify, new Media Asset Revision, quality checks.
- **Non-goals:** Silent overwrite of the original; assuming automatic sync.
- **Dependencies:** RSA-803, RSA-604.
- **Acceptance:** The original revision is untouched; the new revision goes through checks and approval.
- **Owned files:** `reckon_sales_agent/media/canva/export.py`, tests.
- **Tests:** new revision, no overwrite, failure cleanup.
- **Risk:** High (storage invariant). **Lane:** 2. **Reviewer:** lead plus QA/security.

### RSA-805 Canva UI
- **Objective:** "Edit in Canva" and "Bring back from Canva" in Media Studio.
- **Scope:** Buttons, status, plain explanation that changes come back only when exported.
- **Non-goals:** Embedding the Canva editor.
- **Dependencies:** RSA-509, RSA-803, RSA-804.
- **Acceptance:** The explanation is on screen; failures read in plain words.
- **Owned files:** Canva UI JS inside the Media Studio folder, e2e test. **Lead edit:** none expected.
- **Tests:** wiring, e2e where possible.
- **Risk:** Low. **Lane:** 2. **Reviewer:** lead.

### RSA-806 Publishing integrations, approval and scheduling
- **Objective:** Publish approved assets to supported channels with approval and scheduling.
- **Scope:** Build on existing `agents/social.py`, `social_connect.py` and channel providers; approval gates, schedule, kill switch.
- **Non-goals:** Copying publishing code from TryPost or OpenPost (AGPL); auto-publish without approval.
- **Dependencies:** RSA-207, RSA-510.
- **Acceptance:** Nothing publishes without an approved asset and an authorised user; the kill switch and limits stop it; the audit record names who approved.
- **Owned files:** publishing service module and tests assigned by the contract. **Lead edit:** `hooks.py` scheduler entry.
- **Tests:** approval required, kill switch, schedule, Company scope.
- **Risk:** High (publishing). **Lane:** 1 (service) with UI in Lane 2. **Reviewer:** lead plus QA/security.

---

## RSA-EPIC-09 Engagement (Phases 1 and 5, Lane 1)

### RSA-901 Reply classification node
- **Objective:** Wrap existing triage (`agents/triage.py`, `engagement_agent.py`) as a node with a typed contract.
- **Scope:** Node, contract, intents; no behaviour change.
- **Non-goals:** New channels.
- **Dependencies:** RSA-204.
- **Acceptance:** Classification matches existing output for the same fixtures.
- **Owned files:** `reckon_sales_agent/agents/runtime/nodes/engagement.py`, `tests/test_engagement_node.py`.
- **Tests:** fixture parity, unsafe-content handling.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** lead.

### RSA-902 Reply drafts with approval
- **Objective:** Draft replies that wait for a person unless autopilot is on.
- **Scope:** Draft creation, approval, send through existing safety gates.
- **Non-goals:** Auto-reply expansion.
- **Dependencies:** RSA-207, RSA-901.
- **Acceptance:** A send re-checks kill switch, suppression, approval and limits immediately before sending; a prompt-injected inbound message cannot change recipients.
- **Owned files:** `reckon_sales_agent/agents/runtime/nodes/engagement_reply.py`, tests.
- **Tests:** gate re-check, injection fixtures, suppression.
- **Risk:** High (sending). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-903 Notifications through WhatsApp and Desk
- **Objective:** Notify approvers and owners about pending items.
- **Scope:** Use existing channel providers and Frappe notifications; consent respected.
- **Non-goals:** New providers.
- **Dependencies:** RSA-207.
- **Acceptance:** Messages go only to opted-in recipients in the same Company.
- **Owned files:** `reckon_sales_agent/agents/runtime/notify.py`, tests.
- **Tests:** consent, Company, failure.
- **Risk:** High (sending). **Lane:** 1. **Reviewer:** lead plus QA/security.

---

## RSA-EPIC-10 Analytics (Phases 1 and 3, Lane 1)

### RSA-1001 Analytics node
- **Objective:** Wrap `agents/analytics_agent.py` as a node with a typed contract.
- **Scope:** Node, contract, read-only data access.
- **Non-goals:** New metrics.
- **Dependencies:** RSA-204.
- **Acceptance:** Output matches existing results for fixtures; reads are Company-scoped.
- **Owned files:** `reckon_sales_agent/agents/runtime/nodes/analytics.py`, `tests/test_analytics_node.py`.
- **Tests:** parity, scope.
- **Risk:** Low. **Lane:** 1. **Reviewer:** lead.

### RSA-1002 Campaign metrics for media
- **Objective:** Report what media drove (assets per campaign, approvals, usage).
- **Scope:** Aggregations and a report; UI in RSA-1004.
- **Non-goals:** Attribution modelling.
- **Dependencies:** RSA-504, RSA-1001.
- **Acceptance:** Numbers reconcile to the underlying records.
- **Owned files:** `reckon_sales_agent/agents/analytics_media.py`, tests.
- **Tests:** aggregation, empty data.
- **Risk:** Low. **Lane:** 1. **Reviewer:** lead.

### RSA-1003 Cost and budget service
- **Objective:** One service to estimate, reserve, reconcile and enforce budgets for any expensive operation.
- **Scope:** Builds on `usage.py`, `limits_math.py` and `sales_provider_budget`; pure math for decisions; reservations released on failure.
- **Non-goals:** Pricing or invoicing.
- **Dependencies:** RSA-104, ADR-005.
- **Acceptance:** A call over budget is refused before it happens; reservations never leak.
- **Owned files:** `reckon_sales_agent/budget.py`, `tests/test_budget_service.py`. **Lead edit:** shared DocType JSON if fields change.
- **Tests:** reserve, settle, release, exhaustion, concurrency.
- **Risk:** High (cost, billing-adjacent). **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-1004 Cost reporting screen
- **Objective:** A plain "what AI spend this month" view per Company.
- **Scope:** Page and data endpoint; every number labelled; Help entry.
- **Non-goals:** Billing.
- **Dependencies:** RSA-1003.
- **Acceptance:** Numbers match the budget service; phone width works.
- **Owned files:** cost report page and JS; tests. **Lead edit:** `hooks.py`.
- **Tests:** wiring, data endpoint scope.
- **Risk:** Low. **Lane:** 2 (UI). **Reviewer:** lead.

---

## RSA-EPIC-11 Security (Phases 1 to 6, Lane 1)

### RSA-1101 Tenant isolation test suite
- **Objective:** Prove Company A cannot reach Company B through any new DocType, API, job or checkpoint.
- **Scope:** Reusable test helpers and one suite per new surface, building on `tenant.py` and the CI tenant audit.
- **Non-goals:** Changing the tenant model.
- **Dependencies:** RSA-209, RSA-603.
- **Acceptance:** The suite fails if a new tenant DocType lacks a company scope; covers links and background workers.
- **Owned files:** `tests/test_tenant_isolation_*.py`.
- **Tests:** the suite.
- **Risk:** High. **Lane:** 1. **Reviewer:** QA/security.

### RSA-1102 Permission matrix tests
- **Objective:** No role, wrong role, right role for every whitelisted method.
- **Scope:** A generated or table-driven test over new API methods.
- **Non-goals:** Rewriting role definitions.
- **Dependencies:** RSA-1101.
- **Acceptance:** A new whitelisted method without a permission check fails the suite.
- **Owned files:** `tests/test_permission_matrix.py`.
- **Tests:** the suite.
- **Risk:** High. **Lane:** 1. **Reviewer:** QA/security.

### RSA-1103 Secrets and logging safety
- **Objective:** Tokens, keys and customer content never reach logs, errors or API responses.
- **Scope:** Redaction helper, tests that scan error paths, review of existing log calls in new code.
- **Non-goals:** A log platform.
- **Dependencies:** RSA-601.
- **Acceptance:** Injected secrets in fixtures never appear in captured logs or responses.
- **Owned files:** `reckon_sales_agent/redact.py`, `tests/test_redaction.py`.
- **Tests:** redaction patterns, error paths.
- **Risk:** High. **Lane:** 1. **Reviewer:** QA/security.

### RSA-1104 Prompt-injection and untrusted content tests
- **Objective:** Fixtures for hostile web pages, documents and inbound replies across agents.
- **Scope:** Shared fixtures and tests for research, engagement and media references.
- **Non-goals:** A model-based detector.
- **Dependencies:** RSA-303, RSA-902.
- **Acceptance:** None of the fixtures changes a tool call, recipient, approval or budget.
- **Owned files:** `tests/test_prompt_injection.py`, `tests/fixtures/injection/`.
- **Tests:** the suite.
- **Risk:** High. **Lane:** 1. **Reviewer:** QA/security.

### RSA-1105 Audit trail and kill switches
- **Objective:** An audit record for approvals, sends, publishes, Drive connects and budget overrides; kill switches reach the new runtime.
- **Scope:** Audit helper, records, kill-switch checks in runtime and media services.
- **Non-goals:** Turning off the audit of the agent's own actions (never allowed).
- **Dependencies:** RSA-208, RSA-1003.
- **Acceptance:** Each listed action writes an audit entry naming user, Company and decision; the kill switch stops a running graph at the next step.
- **Owned files:** `reckon_sales_agent/audit.py`, `tests/test_audit_killswitch.py`. **Lead edit:** shared DocType JSON.
- **Tests:** entries written, switch honoured mid-run.
- **Risk:** High. **Lane:** 1. **Reviewer:** lead plus QA/security.

### RSA-1106 Failure injection suite
- **Objective:** Provider timeout, Drive revoked, worker restart, duplicate job, budget exhausted, kill switch on.
- **Scope:** Fault-injection fakes and scenarios across runtime, Drive and media.
- **Non-goals:** Load testing (RSA-1203).
- **Dependencies:** RSA-210, RSA-608.
- **Acceptance:** Each scenario ends in a safe, recorded, recoverable state.
- **Owned files:** `tests/test_failure_injection.py`.
- **Tests:** the suite.
- **Risk:** Medium. **Lane:** 1. **Reviewer:** QA/security.

### RSA-1107 Security review and acceptance sign-off
- **Objective:** Release-gate security review of all high-risk work.
- **Scope:** Review notes, findings, retest, written sign-off or blockers.
- **Non-goals:** Fixing findings in code owned by another engineer without an issue.
- **Dependencies:** all high-risk issues of the release.
- **Acceptance:** Zero open high or critical findings, or an explicit owner-accepted exception.
- **Owned files:** `docs/architecture/security-review.md`.
- **Tests:** retests recorded.
- **Risk:** Critical for release decisions. **Lane:** 1. **Reviewer:** owner.

---

## RSA-EPIC-12 DevOps (Phases 0 and 6, Lead)

### RSA-1201 CI extension for the new runtime
- **Objective:** CI installs and tests LangGraph, storage and media code, including the bench job and tenant audit.
- **Scope:** Workflow changes, dependency install, new test discovery, ffmpeg availability for tests that need it.
- **Non-goals:** Removing or skipping any current check.
- **Dependencies:** RSA-201.
- **Acceptance:** A deliberate failing test turns CI red; all current checks still run.
- **Owned files:** `.github/workflows/ci.yml` (lead-owned).
- **Tests:** a scratch run.
- **Risk:** High (it gates every push). **Lane:** Lead. **Reviewer:** owner.

### RSA-1202 Sandbox environment
- **Objective:** A sandbox bench with test Drive, Canva and provider accounts, separate from production.
- **Scope:** Environment definition, test credentials process (names only, no values in the repo), data reset script.
- **Non-goals:** Production changes.
- **Dependencies:** RSA-1201.
- **Acceptance:** End-to-end tests run against sandbox with no production data or secrets.
- **Owned files:** `docs/runbooks/sandbox.md`, `scripts/` additions.
- **Tests:** a documented smoke run.
- **Risk:** Medium. **Lane:** Lead. **Reviewer:** owner.

### RSA-1203 Load and migration testing
- **Objective:** Load tests for queues and Drive uploads; migration tests on a copy of realistic data.
- **Scope:** Scenarios, thresholds, results.
- **Non-goals:** Using customer production data.
- **Dependencies:** RSA-1202.
- **Acceptance:** Results recorded; no unbounded queue or temp growth.
- **Owned files:** `docs/runbooks/load-and-migration.md`, scripts.
- **Tests:** the runs.
- **Risk:** Medium. **Lane:** Lead. **Reviewer:** QA/security.

### RSA-1204 Backup, restore and rollback
- **Objective:** Tested backup, restore and rollback procedures for a release.
- **Scope:** Runbook, rehearsal on sandbox, rollback triggers.
- **Non-goals:** Running them on production without approval.
- **Dependencies:** RSA-1202.
- **Acceptance:** A rehearsed restore meets the target time; the runbook names the approver.
- **Owned files:** `docs/runbooks/release.md`.
- **Tests:** rehearsal log.
- **Risk:** Critical (production-adjacent). **Lane:** Lead. **Reviewer:** owner.

### RSA-1205 Monitoring and metrics
- **Objective:** Application, agent, provider, Drive and release metrics, without secrets or customer content.
- **Scope:** Metric names, emission points, dashboards or alerts as the platform allows.
- **Non-goals:** A new monitoring product.
- **Dependencies:** RSA-208, RSA-604.
- **Acceptance:** Failed runs, provider errors, Drive failures and cost spikes are visible.
- **Owned files:** `reckon_sales_agent/metrics.py`, `docs/runbooks/monitoring.md`, tests.
- **Tests:** emission with fakes; no secrets in labels.
- **Risk:** Medium. **Lane:** Lead. **Reviewer:** QA/security.

### RSA-1206 Production release approval
- **Objective:** The release checklist (blueprint 23) and an explicit owner approval step.
- **Scope:** Release manifest, backup, migration plan, rollback plan, smoke tests, security review reference, release notes.
- **Non-goals:** An agent deploying to production.
- **Dependencies:** RSA-1107, RSA-1204.
- **Acceptance:** Every checklist item is ticked with evidence; the owner approves in writing; deployment is run by the owner.
- **Owned files:** `docs/runbooks/release-checklist.md`.
- **Tests:** none (approval gate).
- **Risk:** Critical. **Lane:** Lead. **Reviewer:** owner.

---

## Open questions for the lead

1. Which image, video, TTS and STT vendors? RSA-502, 702, 704 and 705 wait for the owner's choice.
2. Should `contracts.md` choose `agents/runtime/`, `storage/` and `media/` as the new package names used above?
3. Does the CI tenant audit (`reckon_saas_platform.tenant_audit`) cover new DocTypes automatically, or does each need a registration?
4. Is the checkpointer table a new Frappe DocType, or a separate store (RSA-206)?
5. Publishing (RSA-806): which channels are in scope for the first release?
