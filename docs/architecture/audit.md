# Repository audit (Phase 0)

Date: 2026-12-09. Scope: `reckon_sales_agent` at `main` (`a390372`). Method: the code was read, not inferred from
docs. File references are relative to the repo root. Nothing here was run against a live bench; "verified" means
read in source. Test claims are marked as such.

## 1. What the app is

A Frappe app (`required_apps = frappe, erpnext, crm, reckon_saas_platform`, `reckon_sales_agent/hooks.py:84`) that
adds AI-assisted lead discovery, research, qualification, campaigns, conversations, capture forms and automations
on top of upstream Frappe CRM. It is a SaaS *module* of the Reckon SaaS Platform: every tenant is a Frappe
`Company` on one shared site. About 17.8k lines of Python in the app, 11k lines in `tests/`, 78 test files.
Frappe `>=15,<17`; CI builds on Frappe `version-16`, Python 3.10-3.14 (`pyproject.toml`, `.github/workflows/ci.yml`).

The only runtime dependency declared is `anthropic>=1.0` (`pyproject.toml`). `requests`, `urllib3`, `certifi`,
`cryptography`, `beautifulsoup4` come from Frappe. No LangGraph, Pydantic models, Google, Canva, FFmpeg or media
SDK is present anywhere (grep for `langgraph|canva|google drive|ffmpeg|elevenlabs|veo|fal.ai` finds only
`docs/architecture/CHECKLIST.md` and one test).

## 2. DocTypes

The folder `reckon_sales_agent/reckon_sales_agent/doctype/` holds **46 DocTypes**, not 48 (the 48 entries counted
by `ls` include `__init__.py` and `__pycache__`). Verified by reading every JSON.

| Group | DocTypes | Notes |
|---|---|---|
| Settings | Sales Agent Settings (per Company, 141 fields), Sales Agent Platform Settings (single, vendor only, 101 fields) | Per-Company and platform AI provider, kill switch, autopilot, limits, Password fields for keys/secrets |
| Discovery | Sales Discovery Campaign, Sales Discovery Job, Sales Source Connector, Sales Targeting Profile, Sales Target Location (child), Sales Planned Query (child), Sales Import Job | `Sales Discovery Job` is the only real job record: status, `idempotency_key`, `retry_count`, `error_code` |
| Prospects and research | Sales Prospect (88 fields), Sales Research Report, Sales Research Fact (child), Sales Qualification, Sales Qualification Profile, Sales Business Profile, Sales Market Brief, Sales Market Segment (child), Sales Knowledge Item | Provenance and retention are stored on the prospect |
| Campaigns | Sales Campaign, Sales Campaign Step (child), Sales Campaign Member, Sales Campaign Insight, Sales Outreach Message, Sales Communication Event, Sales Audience, Sales Audience Member (child), Sales Segment, Sales Tracked Link, Sales Message Template, Sales Template Section, Sales Suppression Entry | `Sales Outreach Message` and `Sales Campaign` carry approval fingerprints |
| Conversations and meetings | Sales Conversation, Sales Chat Message, Sales Meeting | |
| Capture and automation | Sales Capture Form, Sales Automation, Sales Automation Run, Sales Webhook Subscription | |
| Social | Sales Social Account, Sales Social Post, Sales Social Post Target (child) | Post image is a Frappe `File` (see risks) |
| CRM bridge | Sales CRM Action | Copilot-proposed CRM changes awaiting approval |
| Governance and metering | Sales Agent Activity, Sales Usage Ledger, Sales Provider Usage, Sales Provider Budget (child) | Audit trail, monthly quota ledger, vendor provider request counts |

Company ownership: 36 DocTypes have a `company` field and are listed in `constants.COMPANY_DOCTYPES`
(`constants.py:45`). The 8 child tables and 2 vendor-wide records (`Sales Agent Platform Settings`, `Sales
Provider Usage`) have none by design. Upstream CRM DocTypes carry a server-managed `rsa_company` custom field
(section 6).

Not present: execution/run record with a graph thread reference, model registry, brand profile, media asset,
Drive connection, approval record DocType (approvals are fields on the content record), Canva design.

## 3. Agents

`reckon_sales_agent/agents/` (43 modules). There is **no framework**: "agents" are plain Python modules that call
the LLM through `providers/` and write Frappe records.

- `orchestrator.py` (882 lines) is the supervisor. `plan(state)` is pure: it turns a snapshot of counts
  (`collect_state`, line 259) into `Step` objects of kind `do` / `ask` / `wait`. `run(company)` (line 496) executes
  the `do` steps through the `DOERS` registry, one `try/except` per step with rollback and a log entry.
  `run_all` (line 532) is an hourly scheduler job over every Company with autopilot on; it calls
  `assert_entitled` per Company. `enqueue_run` / `enqueue_step` (lines 565-582) put a run on the `long` queue
  (`job_id=sales-autopilot-<company>`, deduplicated).
- The five lanes named in the blueprint exist in spirit: Research (`onboarding.py`, `setup.py`,
  `discovery/`, `research/`, `qualification/`, `triage.py`, `contacts.py`, `signals.py`), Content
  (`content.py`, `content_agent.py`, `competitors.py`, `templates.py`, `template_ai.py`, `social_agent.py`),
  Engagement (`engagement_agent.py`, `conversations.py`, `chat.py`, `omni.py`, `voice.py`, `meetings.py`,
  `email_threads.py`), Analytics (`analytics.py`, `analytics_agent.py`, `digest.py`). Extra lanes: Governance
  (`policy.py`, `approvals.py`, `compliance.py`), Deals/Customers/Data Quality (`deals.py`, `customers.py`,
  `data_quality.py`), CRM copilot (`crm_copilot.py`, `crm_actions.py`), `learning.py`, `ownership.py`.
- Contracts are untyped: orchestrator state is a `dict` of counts; steps return strings. Only `Step` and
  `policy.Decision` are dataclasses. No Pydantic anywhere.
- The model "has no tools" by design (`providers/llm.py` docstring): agents call `complete_json(system, user,
  schema)` and validate JSON. This is a strong safety property worth keeping when graphs are introduced.
- State is not checkpointed. The orchestrator is stateless between runs: it re-derives the plan from the database
  each hour. Resumability today is "re-plan from Frappe state", which works because every step is idempotent by
  design, not because progress is saved.

## 4. Providers

- `providers/llm.py`: `LLMProvider` protocol (`complete_json`), `ClaudeProvider` (Anthropic SDK, structured
  output, base-URL override), `OpenAICompatibleProvider` (OpenAI and local Ollama/LM Studio/vLLM), error
  translation to plain messages, provider-side billing, key and usage-limit failures ("You have reached your specified API usage limits ... regain access on <date>") pause the account for an hour
  (`_pause_ai`, `blocks_account`), and `untrusted()` to wrap website text.
- `providers/media/image_claude_svg.py`: Claude-drawn graphics (SVG from the Company's AI, cleaned by `media/svg_safety.py`, drawn by
  `render_svg.py`); see `docs/media-claude-graphics.md`.
- `providers/factory.py`: `choose_ai` (pure) picks provider/model/endpoint per Company with a vendor-controlled
  override switch (`allow_company_ai_override`, `allow_company_ai_endpoints`); `get_llm(company)` builds the
  provider, reads keys from Password fields (company key or platform key), refuses non-HTTPS tenant endpoints and
  validates a tenant endpoint through `research/url_safety.validate_url` (SSRF). There is a pause scope per
  platform provider or per Company.
- `providers/router.py` + `routing.py`: lead-search routing (`places`, `page_context`, `web_search`) across
  connectors with default-then-fallback order and a per-family monthly request cap (`budget_session`,
  `Sales Provider Usage`). Fallback here is silent (the exception from one connector is swallowed and the next
  tried, `router.py` `_first_working`).
- `providers/channels.py`, `sms.py`, `twilio.py`, `brevo.py`, `whatchimp.py`: outbound/inbound channel adapters.
- `connectors/`: 13 lead-source connectors (Brave, Google Places, SerpAPI, Scrapingdog, ScrapingBee, Apify,
  directory crawler, CSV import, fixture, experimental browser-based) behind `connectors/base.py` and
  `registry.py`.
- Not present: model registry (the model is one string in settings, default `claude-opus-5-5`,
  `constants.py:158`), capability/pricing/retention metadata, task-based routing, tenant allowlists, any image,
  video, TTS or STT provider. Speech to text for calls is handled by the Asterisk integration
  (`telephony.py`, `agents/voice.py` summarises transcripts); its provider was not audited in depth.

## 5. Background jobs and scheduler

All background work uses `frappe.enqueue` (Frappe RQ). 28 call sites; entry points:

- `jobs.py`: `enqueue_discovery` (queue `long`, `timeout=3600`, `job_id` + `deduplicate=True`,
  `enqueue_after_commit=True`), `enqueue_research` (batches of 10), `recover_stuck_jobs` (hourly: fails Running
  jobs idle 3 h with `worker_lost`; re-queues Queued jobs idle 30 min, deduplicated), `purge_expired_source_data`
  (daily retention), `worker_status`.
- Other `enqueue` users: orchestrator, onboarding, voice, campaigns (engine, import, verify, webhook delivery),
  automation engine, leads bridge, market research, channels, email threads.
- `hooks.py` `scheduler_events`: hourly (campaign tick, stuck-job recovery, scheduled discovery, social publish,
  orchestrator `run_all`, meeting reminders, LinkedIn sync), daily (retention purge, address verification, social
  token refresh), cron every 5 and 10 minutes plus a daily 08:00 digest, weekly (qualification recalibration,
  campaign analytics).
- `tests/test_enqueue_contract.py` statically checks that job arguments do not use names `frappe.enqueue`
  swallows (`job_name`, `event`, ...). That is a good guard; it exists because of real production bugs.

Observations (see risks): `orchestrator.run_all` runs every Company's whole plan serially inside one scheduler
tick; `run` and `run_step` do not themselves call `assert_entitled` (`run_all` and the API entry points do);
only discovery jobs have a recovery sweep.

## 6. Permissions and tenancy (existing model)

Facts, all verified in source:

1. **Tenant = Frappe Company.** The platform (`reckon_saas_platform`, an external repo) assigns users to a Company
   through *Tenant User Assignment*; `tenant.current_company()` (`tenant.py:35`) calls the platform's
   `require_tenant()`; platform staff (`user_can_bypass_tenant`) may name a Company.
2. **Sales Agent DocTypes** (`constants.COMPANY_DOCTYPES`) are filtered by the platform's
   `tenant_security.get_tenant_owned_query` and `has_tenant_owned_permission` through `permission_query_conditions`
   and `has_permission` in `hooks.py:107-115`. `tenant.validate_company_document` (`doc_events.validate`) calls
   `validate_tenant_owned_doc` (company required and immutable) and `crm_tenancy.assert_links_in_company`, so a
   link to another Company's record is rejected.
3. **Upstream CRM and Frappe DocTypes** are scoped by `crm_tenancy.py` (440 lines): a server-managed custom field
   `rsa_company`, `get_query_conditions`, `has_permission`, `bind_company` (before_insert), `validate_company`,
   `set_tenant_name` (autoname prefix so two tenants can both have "Acme"). Three groups: DATA (21 DocTypes,
   strictly per Company, unowned = invisible), MASTER (9 lists, own entries plus shared read-only defaults) and
   vendor-only CONFIG (`CRM_CONFIG_DOCTYPES`). `CRM Lead/Deal/Organization` use the platform's company rule
   (`PLATFORM_SCOPED`). `File`, `Comment`, `Communication`, `ToDo` are scoped too. Scoping is inactive unless
   `reckon_saas_platform` is installed.
4. **Desk containment:** `desk_guard.py` restricts the Desk to `ALLOWED_PAGES` / `ALLOWED_DOCTYPES` for tenant
   users (`before_request` / `after_request` hooks). `access.py` syncs Sales Agent / CRM roles when a Tenant
   User Assignment changes.
5. **Roles:** `Reckon Sales Agent Admin / Manager / User`, mapped from platform role profiles
   (`constants.PROFILE_ROLES`). `APPROVER_ROLES` are Admin, Manager and vendor roles.
6. **Entitlement:** `usage.assert_entitled(company)` fails closed unless the Company has an active `sales_agent`
   subscription (or is a listed internal Company) and has the agent enabled.
7. **CI guard:** the `bench` job runs `reckon_saas_platform.tenant_audit.assert_scoped` for `module_key =
   sales_agent` and `ci_smoke.isolation()` (`ci_smoke.py:88`) plus Playwright `e2e/tests/isolation.spec.js`.
8. A unit test keeps the `hooks._CRM_SCOPED` list in step with `crm_tenancy` (comment in `hooks.py:25`).

Weak points: 121 `ignore_permissions` uses across the app (scheduler and system writes are expected; each is a
place where isolation depends on the caller passing the right `company`); `usage.get_settings` creates settings
with `ignore_permissions`; 216 `@frappe.whitelist` methods, 18 `allow_guest=True` (webhooks, tracking links,
public forms) each of which must derive the Company from a record, not the request.

## 7. Usage, budgets, audit

- `usage.py`: `reserve(company, usage_type, quantity, reference)` checks `get_used + quantity <= get_limit` and
  inserts a `Sales Usage Ledger` row. Four metered types: Discovery Result, Research Page, AI Call, Message Sent,
  monthly per Company, default limits in `constants.DEFAULT_LIMITS`, platform and Company overrides.
- It counts **calls, not tokens or money**. There is no estimate, no reservation separate from the write, and
  no reconciliation. The check-then-insert is not atomic (two workers can both pass). `reserve` is called at 12
  AI call sites; coverage of every LLM call site was not proven.
- Provider request budgets: `Sales Provider Budget` (child of platform settings) and `Sales Provider Usage`
  (raw SQL increment `router._count`).
- Audit: `Sales Agent Activity` (append-only by convention) via `usage.log_activity(company, action, ref, summary,
  actor_type, agent, policy_outcome)`. `correlation_id` is read from `frappe.local.sales_agent_correlation_id`, but
  **nothing in the app sets that attribute** (grep): the field is always empty today. No trace ID exists.

## 8. Approval and execution policy

- `agents/policy.py` (pure): `MATRIX` of 15 actions to (agent, rule) with rules `automatic`,
  `automatic_within_limits`, `human_approval`, `block`; `decide(action, context)` returns `allow`,
  `needs_approval`, `defer`, `blocked`. Consent, suppression and the Company kill switch override everything for
  contact actions; unknown actions default to human approval. "Approval is a permission boundary, not a
  confidence threshold."
- `agents/approvals.py` (pure): SHA-256 fingerprint of what was approved (message, campaign content+audience+
  schedule, social post). A changed fingerprint voids the approval. `policy.audience_grew_materially` forces
  re-approval when an audience grows by more than half (and 10).
- Used by campaign sending (`campaigns/engine.py`, `presend.py`), social publishing (`social_agent.publish`
  calls `decide("publish_approved_content", ...)`) and compliance review. Approvers are recorded as `approved_by`
  / `approved_on` fields on the content record.
- Gaps against the blueprint: no separate approval record or inbox DocType, no pause/resume of a running
  workflow (approval is a status on a record, picked up by later runs), no scheduled/cancelled state machine
  beyond statuses per DocType.

## 9. Security controls found

Good: SSRF-safe fetcher (`research/url_safety.py`: scheme/port allowlist, public-address check, IP pinning with
SNI, manual redirect validation, size/time bounds); website text wrapped with `llm.untrusted()`; model has no
tools; keys stored in Frappe Password fields; Meta webhook HMAC (`chat.verify_meta_signature`, constant-time);
telephony HMAC (`engagement.verify_signature`); Brevo shared-key compare (`hmac.compare_digest`); MCP endpoint is
read-mostly and explicitly cannot send, approve or delete (`api_mcp.py`); suppression and consent enforced in
`policy.decide`; retention purge (`jobs.purge_expired_source_data`).

Gaps: webhook handlers were not seen to validate timestamps or replay (Meta signature only covers the body); no
secret or dependency scanning in CI; the Brevo webhook uses a static shared key rather than a signature;
`provider_reason()` text from providers reaches `LLMError.detail` (check for key echo before logging more
widely); Playwright/e2e run is not in CI (only `unittest` and the bench smoke).

## 10. Storage of files and media

- No generated media exists yet. Frappe `File` is used for: connector credential/CSV attachments
  (`connectors/registry.py:241`), campaign/capture imports, and the **social post image**
  (`agents/social_agent._image`, line 143: reads a `File`, requires it to be public so Meta can fetch it).
- `File` is tenant-scoped through `crm_tenancy` (`hooks._CRM_SCOPED` includes `File`).
- Implication for ADR-004: customer-generated media must not land in `File`. The existing social-image upload is
  user-supplied reference/publishing material today; the owner needs to decide whether it migrates to Drive (open
  question in the report).

## 11. CI, tests, deployment

- `.github/workflows/ci.yml`, triggered on every push and PR: job `unit` (Python 3.10/3.11/3.12 matrix):
  `ruff check .`, JSON validity, `python -m unittest discover -s tests`, `node --check` on every JS file. Job
  `bench` (75 min limit): real Frappe v16 + MariaDB 11.8 + two Redis, installs erpnext, crm,
  reckon_saas_platform (from `TechwithZakir/Reckon-SaaS-Platform` `main`, unpinned) and this app, migrates, runs
  `ci_smoke.run` and the tenant scoping audit.
- Tests: 78 files, about 11k lines, `unittest` without a bench (pure modules, mocks, AST checks); the bench smoke
  (`ci_smoke.py`, 318 lines) covers conversation, isolation, capture/segments/automation, verify/API/webhooks/MCP,
  insights. `e2e/` holds two Playwright specs (not wired into CI).
- Missing from CI against blueprint 12.5: formatter check, secret scan, dependency vulnerability scan, licence
  scan, package build, API contract tests, Drive invariant tests, coverage, action pinning to SHAs
  (`@v4`/`@v5` tags are used).
- Deployment: `scripts/deploy.sh` (57 lines); production server notes are in the owner's memory, not the repo.
- Branches: `main` only; no PR template, CODEOWNERS or branch protection in the repo (Track B adds templates).

## 12. Technical debt and risks

Ranked by impact on the extension work.

| # | Item | Evidence | Impact | Suggested handling |
|---|---|---|---|---|
| 1 | Unmetered cost: usage counts calls, not tokens or money; reserve is not atomic | `usage.py` `reserve` | Media and video would blow budgets | Add estimate/reserve/reconcile around providers (ADR-005); atomic increment |
| 2 | No trace/correlation ID | `correlation_id` never set | Cannot trace a graph execution | Set it at job entry; store on execution record |
| 3 | Worker re-validation is partial | `orchestrator.run/run_step` lack `assert_entitled`; callers do | Queued work could outlive entitlement or a kill switch | One `revalidate(company, user, action)` helper called at the top of every job (ADR-003) |
| 4 | Serial per-Company loop in a scheduler tick | `orchestrator.run_all` | One slow or failing Company delays all; scheduler timeout | Enqueue one job per Company (already available: `enqueue_run`) |
| 5 | Recovery only for discovery jobs | `jobs.recover_stuck_jobs` | Other long jobs (research, import, verify, orchestrator) can silently stall | Generic execution record with heartbeat |
| 6 | Silent provider fallback | `router._first_working` | Violates blueprint 6.3 "fallback explicit and logged" | Log fallbacks; registry-driven policy |
| 7 | Single-model setting, no registry or pricing | `constants.DEFAULT_AI_MODEL` | Cannot route or cost by model | ADR-005 registry |
| 8 | Untyped agent I/O | dict state, string results | Hard to wrap in a graph safely | Pydantic contracts in `contracts.md` (lead) |
| 9 | 121 `ignore_permissions`, 216 whitelisted methods, 18 guest endpoints | greps | Isolation depends on discipline | Keep `tenant_audit` in CI; add negative cross-tenant tests per new API |
| 10 | CI is unpinned and thin | `ci.yml` | Supply-chain and licence risk; unpinned platform repo `main` | Add scans, pin actions, pin the platform ref |
| 11 | `reckon_saas_platform` is an external dependency not in this repo | `hooks.py:_TENANT` | Tenant contract owned elsewhere; changes there can break isolation | Treat its `tenant_security` API as a frozen contract; version it |
| 12 | Raw SQL f-string in `router._count` | `router.py` | Table name is a constant, so not injectable, but a pattern to avoid | Use `frappe.qb` |
| 13 | Many `frappe.db.commit()` inside services (98) | grep | Breaks transaction atomicity if reused inside a graph node | Define node transaction boundaries in the contract |
| 14 | Docs describe live features as "built, not yet tested on a live site" | `docs/roadmap.md:3` | Unknown production behaviour for several agents | Sandbox acceptance run in Phase 6 |
| 15 | Social image in Frappe `File` | `social_agent._image` | Conflicts with the Drive-only rule once media exists | Owner decision (see open questions) |

## 13. Reuse map for the extension

Reuse as is: `policy.py`, `approvals.py`, `providers/llm.py` + `factory.py` (extend), `usage.py` (extend),
`research/url_safety.py`, `crm_tenancy` / `tenant.py` / `desk_guard.py`, the enqueue contract test, `ci_smoke`.
Wrap, do not rewrite: `orchestrator.plan` and the DOERS, each specialist agent module. New: execution record,
typed contracts, graph package, Drive service, media DocTypes, model registry, provider adapters for media.

## 14. Animated-slide video (22 Dec 2026)
`reckon/html-scenes` video service: fixed safe page templates filled by Claude (typed JSON), Chromium frames, FFmpeg encode
through the existing isolated runner, Drive-only save. Details and limits: `docs/media-claude-video.md`.
