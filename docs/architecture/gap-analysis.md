# Gap analysis: blueprint v1.0 vs repository

Date: 2026-12-09. Source: `docs/Extended_SalesAgent.docx`. Evidence: `audit.md` (read it for file references).
Legend: **Have** = works in the repo today; **Partial** = something exists but short of the requirement;
**Missing** = nothing in the repo. Where the owner's decisions replaced the blueprint, that is noted.

| Blueprint section | Requirement | Status | What exists / what is missing |
|---|---|---|---|
| 1 Executive summary | Frappe-based platform, lead to analytics workflow | Have | Discovery, research, qualification, campaigns, engagement, analytics all exist |
| 1.1 Decisions | Frappe, Python, RQ, MariaDB | Have | `frappe.enqueue` used throughout |
| 1.1 | LangGraph orchestration | Missing | No dependency, no graph. Hand-built `agents/orchestrator.py` |
| 1.1 | Google Drive media storage | Missing | No Drive code |
| 1.1 | Canva, FFmpeg workspace | Missing | None |
| 1.1 | Source control PRs, protected branches | Replaced | Owner rule: push to `main`, no PR flow (ADR-010) |
| 2.1 Sales Intelligence | Discovery, research, enrichment, scoring, competitors, evidence, CRM sync | Have | `discovery/`, `research/`, `qualification/`, `agents/competitors.py`, `Sales Research Fact`, `crm_sync.py`. Bangladesh-focused today |
| 2.2 Campaign Management | Planning, segmentation, KPIs, calendars, budgets, approval, tracking | Partial | Campaigns, steps, audiences, segments, approval fingerprints, analytics exist. No content calendar, no campaign budget field |
| 2.3 AI Content Studio | Copy, social, email, English and Bangla | Partial | `content_agent.py`, `templates.py`, `social_agent.py`, `translations/`. Blog, landing-page, ad-copy, brand-tone enforcement not found; no versioned skills |
| 2.4 Media Studio | Image, carousel, video, voice, brand assets, Canva | Missing | Nothing generates media |
| 2.5 Engagement | Classification, drafts, summaries, human-approved sends, WhatsApp | Have | `engagement_agent.py`, `conversations.py`, `omni.py`, `chat.py`, WhatsApp/Meta/SMS/email providers |
| 2.6 Analytics | Conversion, campaign, cost, insights | Partial | `analytics*.py`, `campaigns/analytics.py`, `digest.py`. Provider cost tracking is request counts only (no money) |
| 3.1 Layer 1 UI | Desk workspaces | Partial | Desk pages for Sales Agent (Agent Studio, Campaign Studio, Review, Inbox, Meetings, Templates, Channels, Capture, Automation, Analytics, Setup). Missing: Media Studio, Brand Settings, Drive Connections, Canva Designs, Approval Inbox as such (a "Needs you" inbox exists in Agent Studio), Usage and Billing page (limits panel exists) |
| 3.1 Layer 2 Business app | Tenant, leads, campaigns, approvals, provider config, usage, audit | Have | Covered by existing DocTypes; media metadata missing |
| 3.1 Layer 3 Orchestration | Supervisor, workflow state, retry, HITL pause, checkpoints, limits | Partial | Supervisor-like `plan/run` exists; stateless re-planning; no checkpoints, pause/resume, iteration cap, cancellation |
| 3.1 Layer 4 Providers | LLM, search, image, video, TTS, STT, Canva, Drive, WhatsApp, social, ERPNext | Partial | LLM, search, places, WhatsApp, SMS, email, social, ERPNext CRM sync. Missing image, video, TTS, STT, Canva, Drive |
| 3.1 Layer 5 Infra | Redis/RQ, MariaDB, checkpoint store, temp workspace, FFmpeg, monitoring | Partial | RQ, MariaDB, CI/deploy script. Missing checkpoint persistence, temp workspace, FFmpeg, monitoring dashboards |
| 3.3 Ownership | No second business DB in LangGraph; no bypass of Frappe services | Have (principle) | Frappe is the only store; to be enforced when the graph is added (ADR-001/002) |
| 4.1 Supervisor | Intent, plan, assign, track, failures, approval, limits, summary | Partial | `orchestrator.plan` covers plan/assign/approval asks; no intent parsing from an objective, no execution limits |
| 4.2 Research Agent | Search, extract, evidence, score, report; untrusted input | Have | Evidence facts, SSRF-safe fetch, `untrusted()` wrapper |
| 4.3 Content Agent | Strategy, copy, Bangla/English, brand voice via versioned skills | Partial | Copy and social exist; no versioned skills, no tenant brand profile DocType (a Business Profile exists) |
| 4.4 Media Agent | Brief to uploaded asset | Missing | |
| 4.5 Engagement Agent | Classify, draft, escalate, approval before send | Have | Policy matrix enforces approval, consent, suppression |
| 4.6 Analytics Agent | Reports from recorded data only | Have/Partial | Uses recorded data; fabrication guard not audited |
| 4.7 Execution contract | Pydantic `AgentExecutionInput/Result` | Missing | Agents take positional args and return strings/dicts |
| 5.1 LangGraph requirements | Typed state, routing, checkpoints, resume, HITL, retry, limits, timeout, cancel, trace IDs | Missing | |
| 5.3 State design | No secrets, references to Frappe records | Missing (design) | To be defined in contracts |
| 5.4 Checkpoint and recovery | Resume after restart, timeout, deploy | Partial | Discovery jobs have recovery sweep and idempotency key; nothing generic |
| 5.5 Frappe integration | Validate, create execution record, check permission/budget, enqueue, revalidate in worker | Partial | `enqueue_discovery` follows the pattern for one job type (record, idempotency key, concurrency limit, `enqueue_after_commit`). No generic execution record; worker revalidation inconsistent |
| 6.1 Provider categories | Multi-provider by task | Partial | LLM: Anthropic, OpenAI, local. Others missing |
| 6.2 Model registry | Capabilities, pricing, retention, allowlist | Missing | One model string per provider |
| 6.3 Routing policy | By task, quality, language, budget, data class; explicit logged fallback | Partial | Tenant override rules and search fallback exist; fallback silent; no task routing |
| 6.4 Usage and cost | Per-service metrics, estimate, reserve, reconcile | Partial | Monthly call quotas (`Sales Usage Ledger`), per-family request caps; no cost, tokens, units, reservation, reconciliation |
| 7 Media Studio | Image, carousel, video, voice, skills, QC | Missing | |
| 7.2 Skills | Versioned `skills/media/*` | Missing | Track B scaffolds `skills/` |
| 8 Google Drive | OAuth per tenant, folders, upload, verify, temp lifecycle, 8 DocTypes | Missing | No code, no DocTypes. Existing `File` use is limited (audit section 10) |
| 8.5 OAuth security | Encrypted tokens, minimum scope, revocation | Partial (pattern) | Password fields and social token refresh show the pattern (`agents/social_connect.py`) |
| 9 Canva | OAuth, design, export as new revision | Missing | Gate: eligibility check first (ADR-008) |
| 10 Open-source reuse | Skills, licence register, notices | Missing | Track B creates the register and notices |
| 11 Multi-agent development | Roles, worktrees, contract freeze | Partial | Owner chose two parallel sessions and push to `main`; contract freeze pending (lead) |
| 12 Governance | Branches, PR template, CODEOWNERS, risk merge policy | Replaced / Missing | Blueprint model replaced by owner's push-to-main rule; risk-based review kept (ADR-010). Templates by Track B |
| 12.5 Required CI | Ruff, format, pytest, install, migrate, API contract, tenant, permission, secrets, deps, licence, build, Drive invariant | Partial | Have: ruff, unit tests, install, migrate, smoke, tenant audit. Missing: format check, secret/dependency/licence scans, build, contract tests, Drive invariants |
| 13 CI/CD | Dev / sandbox / production, release manifest, backup, rollback | Partial | `scripts/deploy.sh`; no sandbox pipeline, manifest or protected environment in repo |
| 14 Internal API | Versioned `api.v1.*`, media endpoint pattern | Missing | Current APIs are unversioned flat modules (`api_*.py`); the validate/estimate/budget/enqueue sequence exists for discovery only |
| 14.2 Webhooks | Signature, timestamp, replay, tenant mapping, size, idempotency | Partial | Signatures on Meta and telephony, key on Brevo; webhook subscriptions delivered by `webhook_service`; no timestamp/replay evidence |
| 15.1 Tenant isolation | Server-side, every query, credentials, usage | Have | Company model, hooks, `tenant_audit` in CI. Needs tests for every new DocType |
| 15.2 AI execution controls | Permissions, consent, budget, approval, limits, kill switch | Partial | Consent, suppression, kill switch, approval, quotas exist; execution limits and cancellation do not |
| 15.3 Prompt injection | Untrusted input, allowlists, SSRF, structured extraction | Have/Partial | Strong base (no tools, `untrusted()`, SSRF fetcher). No automated injection test suite seen |
| 15.4 Media processing security | MIME, size, FFmpeg isolation, path traversal | Missing | |
| 15.5 Publishing controls | Draft, pending, approved, scheduled, sent, failed, cancelled; who approved which revision | Partial | Statuses and approval fingerprints on posts, messages, campaigns; approver recorded. No revision concept |
| 16 Observability | Trace IDs, metrics, dashboards | Missing/Partial | Activity log and error log only; no trace ID, queue or provider metrics |
| 17 Testing | Unit, integration, security, failure injection, E2E | Partial | Large unit suite and bench smoke; no failure injection, no CI e2e |
| 18 Roadmap | Phases 0-6 | Tracked | `docs/architecture/CHECKLIST.md` |
| 19 First ten days | Audit, freeze, governance, foundation | In progress | This phase |
| 20 Epics | RSA-EPIC-01..12 | Missing | Track B: `docs/architecture/backlog.md` |
| 21 ADRs | ADR-001..010 | Delivered | `docs/architecture/adr/` |
| 22 Risks | Mitigations | Tracked | `audit.md` section 12 extends them |
| 23 Release checklist | Gates | Missing | Phase 6 |

## Summary

- The business layer (Layer 2) and tenant model are strong and reusable; the blueprint's non-negotiables 3.3 are
  already respected by existing code.
- The orchestration layer exists in a lightweight, stateless form. LangGraph adds checkpointing, pause/resume and
  limits. It is an addition around a working planner, not a rewrite.
- Everything media related (Drive, Media Studio, video/voice, Canva) is new work.
- Cross-cutting gaps that block safe extension: typed contracts, execution record plus trace ID, worker
  revalidation, cost-aware usage (estimate, reserve, reconcile), model registry, and CI scans.

## Blueprint statements to correct or clarify

1. Blueprint 12 (PRs, `develop`, protected branches) conflicts with the owner's push-to-main rule. ADR-010 records
   the replacement and keeps the risk-based review idea.
2. Blueprint appendix B says "Never push directly to main". Track B's `CLAUDE.md` must follow the owner's rule.
3. Blueprint paths (`docs/adr/`, `docs/RECKON_SALES_AGENT_ENGINEERING_BLUEPRINT.md`) differ from the repo
   (`docs/architecture/adr/`, `docs/Extended_SalesAgent.docx`). The repo layout wins.
4. Blueprint assumes API paths `reckon_sales_agent.api.v1.*`; the app uses flat `api_*.py` modules and one
   `api.py`. Versioning new endpoints is possible (new `api_v1_*` modules or `api/v1/` package), but an existing
   public API (`api_public.py`, `api_mcp.py`) already has external consumers. Decision needed (open question).
