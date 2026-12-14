# Conformance: stream S1 (agents, runtime and campaign flow)

Design: `docs/Extended_SalesAgent.docx` sections 2.1 to 2.3, 2.5, 2.6, 3, 4.1 to 4.7, 5.1 to 5.5, 15.2, 17.5 steps 1 to 6
and 11. Written 2026-12-13 on `main` (ccb6375 plus the working tree of the five parallel streams).

Status: **done** = implemented and covered by a unit test; **partial** = works but the design asks for more;
**missing** = not in the repo. "Not bench-verified" means only unit tests with fakes ran; the sandbox bench has not run it.

## 2.1 Sales Intelligence

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| B2B prospect discovery | done | `discovery/`, `agents/orchestrator.py` (`start_discovery`, `keep_finding`) | Existing; runs from autopilot and, through `draft_campaign`/`research_market`, from graph runs |
| Company and website research | done | `research/runner.py`, runtime action `research_company` | Runtime now returns the facts as `EvidenceItem`s (`runtime/evidence.py`, `tests/test_runtime_nodes.py::EvidenceTests`) |
| Contact and decision-maker research | partial | `agents/contacts.py` (finds emails from websites) | No decision-maker identification. Needs a lawful source decision from the owner before building |
| Lead enrichment | partial | `agents/data_quality.py`, `agents/contacts.py`, `research/` | Phone/email cleaning and email finding exist; no firmographic enrichment provider |
| Lead scoring | done | `qualification/`, `agents/policy` action `score_lead` | Existing |
| Qualification | done | `qualification/`, orchestrator `auto_triage`/`ai_triage` | Existing |
| Competitor intelligence | done | `agents/competitors.py`, `watch_competitors` step | Existing |
| Market research | done | `research/market.py`, graph action `research_market` | Now guarded against double runs (see 4.1) |
| Evidence-backed reports | done | `Sales Research Report` + facts; runtime evidence mapping | Fact with a source and not an inference is `verified`; everything else is kept and marked unverified |
| CRM synchronisation | done | `crm_sync.py`, autopilot `auto_sync_to_crm` | Existing |

## 2.2 Campaign Management

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Campaign planning | done | `runtime/planner.py::build_plan`, `tests/test_runtime_planner.py` | Objective in, ordered plan out |
| Target audience definition | done | `campaigns/audience*.py`, `campaigns/segments.py` | Existing |
| Industry and territory segmentation | partial | targeting profiles, segments | Industry is explicit; territory is a free-text market on the profile, no structured territory model |
| Objectives and KPIs | partial | `Sales Campaign.goal`; pilot metrics in `campaigns/analytics.py` | Goal is text; no stored numeric KPI targets. Needs a DocType field (lead) |
| Sales and marketing strategy | partial | `research/market.py` brief and segments | Strategy is the market brief; no separate strategy document |
| Content calendars | partial | step `delay_days` and `send_window` give the schedule | No calendar view or calendar object; derivable, not stored |
| Campaign budgets | partial | `daily_limit`, Company AI quota, media monthly budget, per-run `budget_limit` | No campaign-level budget amount field. Needs a DocType field (lead) |
| Campaign approval | done | `api.approve_campaign`, runtime `launch_campaign` (new), `tests/test_runtime_policy_wiring.py` | Approval is bound to the campaign content fingerprint |
| Execution tracking | done | Agent Execution records, `list_executions`/`get_execution` with steps, `runtime/views.py` | New in S1 |

## 2.3 AI Content Studio

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Marketing copywriting, sales messages, email campaigns | done | `agents/content_agent.py::write_sequence`, `campaigns/template_content.py` | Existing |
| Social media posts | done | `agents/social_agent.py` | Existing; not a graph action yet |
| Product descriptions, landing page content, blog articles, advertising copy | missing | none | Content Agent writes message sequences and social posts only. Needs new content kinds and a store for them (DocType, lead) |
| Bangla and English | done | `Sales Campaign.language`, content prompts, media `language` | Existing |
| Brand tone and style enforcement | partial | `content_agent._brand`, `rule_check`, `check_campaign` | Company brand and rules are applied to sequences; the media Brand Profile is separate and not read by the Content Agent |

## 2.5 Engagement

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Response classification | done | `campaigns/replies.py`, `engine.classify_and_follow_up` | Existing |
| Follow-up suggestions | done | `agents/engagement.py`, `agents/omni.py`, `draft_replies` | Existing |
| Conversation summaries | done | `agents/conversations.py`, `agents/digest.py` | Existing |
| Response drafting | done | `agents/omni.py::draft_reply`, `engagement_agent.answer_question` | Existing |
| Engagement tracking | done | Sales Communication Event, `campaigns/metrics.py` | Existing |
| Human-approved communication | done | `campaigns/engine.py::send_message`, `tests/test_runtime_policy_wiring.py::WhatsAppPathTests` | See the WhatsApp check below |
| WhatsApp where supported | done | `providers/channels.py`, `engine.send_message` | Consent, 24-hour window, template, approval, kill switch all checked |

WhatsApp and Engagement Agent verification (task item "verify the existing WhatsApp path routes through approval"):
`providers.channels.send` is imported by `campaigns/engine.py` only (test). `send_message` checks, in this order: kill
switch, campaign and member active, suppression and do-not-contact, reachability (recorded WhatsApp opt-in), the
24-hour window or template, the campaign approval fingerprint, then `policy.decide("send_approved_message")` with the
message's own fingerprint, entitlement, sending hours, daily limits, allowlist, warm-up, pacing, and only then `send`.
A person's own reply (`omni.compose`) is approved by that person and goes through the same function; an AI answer goes
through `decide("answer_routine_question")` first and `Sales Agent Settings.auto_answer_questions`. One tenant setting can relax
this: `Sales Agent Settings.human_approval_required = 0` lets messages go without a per-message approval (design 4.5
allows "approval appropriate to the tenant's configuration"); it still never bypasses suppression, consent, kill
switch or limits. Existing behaviour was already correct; no code change was needed, a regression test now pins it.

## 2.6 Analytics

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Lead conversion, campaign performance, engagement metrics | done | `agents/analytics_agent.py::dashboard`, `attribution_rows` | Existing |
| Media generation usage, provider cost | done | `agents/analytics_media.py` (reads Media Generation Usage/Job), `tests/test_analytics_media.py` | New typed reader; read-only (test asserts no writes) |
| Approval waiting time | done | `analytics_media.summarise_waits` (creatives), `runtime/observability.py` (agent runs: `approval_wait_seconds`) | Run waits are recorded at decision time in `Agent Execution.summary` |
| Sales pipeline analysis | done | `agents/deals.py`, `forecast`, dashboard deals | Existing |
| AI performance insights, campaign recommendations | done | `analytics.recommendations` + `analytics_media.ai_recommendations`, dashboard keys `recommendations`, `media`, `agent_runs` | Rule-based from recorded data; says "not enough data" rather than inventing |

## 3 Architecture rules

| Requirement | Status | Evidence |
|---|---|---|
| No second business database in LangGraph | done | checkpoints in `__sales_agent_checkpoint` only; state holds ids (`runtime/state.py`, `tests/test_runtime_state.py`) |
| Agents never bypass Frappe services | done | nodes call `agents/*` and `campaigns/engine.send_message`; new `launch_campaign` replicates `api.approve_campaign` through Frappe docs and `build_members` |

## 4.1 Supervisor

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Understand intent, select workflow, create plans | done | `runtime/planner.py`, `ExecutionService.preview/create_from_objective`, endpoints `get_plan_preview`, `create_campaign_execution` | Rule-based builder; no model call, by design (pure and testable) |
| Assign tasks, track execution | done | graph `route`, Agent Execution, `views.build_steps` | |
| Handle failures | done | `_fail_safely`, retry endpoint (`retry_execution`), recovery sweep | New retry |
| Request user approval | done | approval gate, fingerprint, `resume_execution` | |
| Enforce execution limits | done | iteration limit, timeout, cancel, budget in `route` | |
| Summarise final results | partial | Agent Execution `summary` (steps, statuses, notes) | No natural-language final summary; the steps list is the summary |
| Never bypass permission, budget, consent, approval | done | `revalidate` every step; `policy.decide` in every node; kill switch | New: customer-facing actions bound to content (`runtime/bindings.py`) |

## 4.2 Research Agent

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Search, research sites, extract info, segments, competitors | done | existing agents; graph actions `research_company`, `research_market` | |
| Evidence source or marked unverified | done | `runtime/evidence.py` | New mapping from facts to `EvidenceItem` |
| External content untrusted | partial | `research/` strips and wraps page text (`untrusted()`), robots, domain checks | SSRF and prompt-injection hardening is S6's; research still commits inside `research_prospect` (existing, see risks) |

## 4.3 Content Agent

| Requirement | Status | Notes |
|---|---|---|
| Strategy, messaging, sales copy, social, email, localisation | done | existing |
| Blog, product advertising | missing | see 2.3 |
| Versioned skills and tenant brand configuration | partial | Content Agent uses Company brand fields; versioned `skills/` are used by Media only. Needs a skills loader shared with Content (lead decision) |

## 4.4 Media Agent (runtime side)

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Image, carousel, video storyboard actions | done | `generate_media`, `generate_video` actions, planner adds them | Stops at needs review; never publishes; job key from task id |
| Media budget | done | `revalidate(media_amount=...)`, `FrappeChecks.media_budget_available`, `tests/test_runtime_views.py::MediaBudgetTests` | Checked at create and again before each media step, in addition to the AI quota |
| Canva | done (by design) | no agent action; planner test `test_canva_is_never_a_step` | Canva stays user-driven |

## 4.5 Engagement Agent

| Requirement | Status | Evidence |
|---|---|---|
| Classify, intent, summarise, draft, suggest | done | existing (`engagement_agent`, `omni`, `conversations`) |
| Sending needs explicit policy and approval | done | `send_approved_message` action: policy, fingerprint bound to campaign and exact messages, then `engine.send_message` (all checks again); `tests/test_runtime_policy_wiring.py` |

## 4.6 Analytics Agent

| Requirement | Status | Evidence |
|---|---|---|
| Reporting, conversion, engagement, cost, provider usage | done | `dashboard` + `analytics_media` |
| Recommendations from actual data only | done | `ai_recommendations`; empty media returns no media advice |

## 4.7 Agent execution contract

| Requirement | Status | Evidence |
|---|---|---|
| Typed interface at boundaries | done | `contracts/agents.py`; per-action Pydantic inputs in `runtime/nodes.py`; `CampaignObjective`, `MediaAnalytics` dataclasses |
| No unvalidated dicts as primary contract | partial | runners still return a `dict` (`output`, `evidence`, `usage`) that the node validates into `AgentExecutionResult`; the validation is the boundary |

## 5.1 to 5.5 LangGraph

| Requirement | Status | Evidence | Notes |
|---|---|---|---|
| Typed state, routing, specialist nodes, conditional edges | done | `runtime/state.py`, `graph.py` (new `governance` node for `launch_campaign`) | |
| Checkpointing, resumable, human-in-the-loop | done | `checkpointer.py`, approval gate | Not bench-verified: the approval pause and resume are covered by unit tests only (as the checklist says) |
| Retry, iteration limit, timeout, cancellation | done | `nodes.run_with_retry`, `route` | |
| Error recovery | done | recovery sweep, `retry_execution` | |
| Trace identifiers | done | `trace_id` in state, record and every log event | |
| Observability (not a design item in 5, needed by 16) | done | `runtime/observability.py` events and `metrics_snapshot` | New |
| Resumable after worker restart/deploy/approval wait | done | `tests/test_runtime_e2e.py`, `tests/test_acceptance_flow.py` | Provider timeout and storage interruption are covered by typed retryable errors, not by a dedicated injection test (S6) |
| Thread reference in the execution record | done | `Agent Execution.thread_ref` | |
| Frappe RQ start; validate, record, permissions, budget, enqueue, worker revalidates | done | `ExecutionService.create`, `execute`, `ports.enqueue` | |

## 15.2 AI execution controls

| Control | Status | Evidence |
|---|---|---|
| Tenant, user permission | done | `revalidate`, `_owned`, record ownership checks in every runner and binding |
| Consent | done (in sender) | `reachability` and `is_suppressed` inside `send_message`; the node cannot judge per-recipient consent, so it leaves that to the sender |
| Business policy, approval state | done | `policy.decide` in every node; `within_limits` is set True in the node and enforced by the sender's limits (a known simplification: the node does not read daily limits) |
| Budget | done | AI quota and media budget |
| Execution limits, kill switches | done | iteration, timeout; kill switch re-checked per customer-facing step and again in the sender |

## 17.5 End-to-end acceptance (S1 steps)

`tests/test_acceptance_flow.py` runs the whole flow with fakes (no bench).

| Step | Status | Evidence |
|---|---|---|
| 1 User creates a campaign (objective) | done (fakes) | `preview` and `create_from_objective` |
| 2 Research Agent researches prospects | done (fakes) | research steps with evidence |
| 3 User reviews research evidence | done (fakes) | evidence kept in state, verified and unverified marked |
| 4 Content Agent prepares content | done (fakes) | `generate_draft` step |
| 5 Media Agent generates a creative | done (fakes) | real `run_generate_media` with a recording fake service; result `needs_review`; one job per task key |
| 6 Output waits for approval | done (fakes) | launch and send each stop; a changed campaign voids the approval; a rejection ends the run |
| 11 Engagement and analytics records available; tenant isolation; usage and cost recorded; failed jobs recoverable | done (fakes) | cost sum, `metrics_snapshot`, other Company denied, crash during send recovered with no repeat of launch or media |
| 7 to 10, 12 to 14 | out of scope | media, Drive, Canva, cleanup streams |

## Risks and gaps found (not closed)

1. `research/runner.py::research_prospect` and several doers call `frappe.db.commit()`. The design (contracts section 4)
   says nodes must not commit. Existing code, owned elsewhere in Lane 1; left unchanged. Graph checkpoints are flushed
   per node anyway.
2. `launch_campaign` repeats the few lines of `api.approve_campaign` (`api.py` is not an S1 file). If the API changes,
   change `runtime/nodes.py::_run_launch_campaign` too, or move both to one service function.
3. The guard uses `SET NX EX` through `frappe.cache`. Not bench-verified on Frappe v16; it falls back to a non-atomic
   get/set if the wrapper rejects the arguments.
4. `Agent Execution.summary` is now a JSON object `{"tasks": [...], "approval_wait_seconds": n}`; old rows (a list) are
   still read.
5. Missing content kinds, KPI and budget fields, decision-maker research and territory model (above) need owner
   decisions and DocType changes by the lead.
