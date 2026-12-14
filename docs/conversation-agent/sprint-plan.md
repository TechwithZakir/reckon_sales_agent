# Conversation Agent: sprint plan (CA1 to CA5)

Status: **approved by the owner 2026-12-14; Step 0 done (see `step0-report.md`)** (Sprint CA0). Companion files: `design.md` (what), `contracts.md` (frozen signatures), `audit.md`
(starting point), `research.md` (licence and clean-room rule). Workflow follows `CLAUDE.md`: work lands on `main` through the
lead (no PRs, no held branches), rebase before pushing, read CI after every push. Developers commit nothing; they report
changed files, migration needs and security implications.

Sourcing rule for every sprint (owner decision 2026-12-14, details in `SOURCES.md`): you **may read, port and adapt MIT-licensed Chatwoot core files that
are on your sprint's allow-list below**, at the pinned commit, outside `enterprise/` only. You **must never open anything under `enterprise/`**.
Features marked **clean-room** are built from `design.md` and public product descriptions only. Per ported file: run the port-time checklist
(`SOURCES.md` R5), add the header comment, and report the port-log row to the lead *before* anything is committed (the lead edits `SOURCES.md`,
`THIRD_PARTY_NOTICES.md` and `THIRD_PARTY_SOURCE_REGISTER.md`). No Chatwoot names, branding, assets, UI text or icons.
Port to our idioms; our security model (design 8.2), tenancy and policy override any upstream behaviour.

## 0. Step 0: lead pre-work (before parallel work starts, about half a day)

The lead alone does these, so that CA1-CA4 touch disjoint files afterwards:

1. Freeze `contracts.md` and create `reckon_sales_agent/conversations/types.py` (section 1 of contracts) and empty module stubs with the
   signatures from `contracts.md` (bodies `raise NotImplementedError`), so every sprint can import.
2. `tests/conv_fakes.py`: in-memory fakes of the contracts (fake channel adapter, fake Drive, fake LLM, fake clock) used by all sprints' tests.
3. Edit shared DocType JSON: add the new fields to **Sales Conversation** and **Sales Chat Message** (design 4.1); add the status options.
4. Create the DocType folders and JSON for every new DocType in design 4.2 (empty controllers). Ownership of each DocType's
   later edits is assigned below; JSON edits after step 0 go through the lead unless listed as owned.
5. `constants.py`: `USAGE_SUPPORT_AI`, limit field, `VIEWER_ROLE`, `COMPANY_DOCTYPES`, `CONV_REALTIME_EVENT`; add the Viewer role fixture and
   the `monthly_support_ai_limit` field on Sales Agent Settings and Platform Settings (shared JSON).
6. `hooks.py`: `permission_query_conditions` and `has_permission` for the new DocTypes, `website_route_rules`
   (`/help/...`, `/chat/...`, `/rate/<token>`), scheduler entries (below), `doc_events` for `Help Article` (reindex), `Communication` email hook if changed.
   `patches.txt`: `backfill_conversations` (CA1 writes the patch file; the lead registers it).
7. Sidebar/workspace entries for the new pages (all routes in design 6), `translations/bn.csv` merge slot, and `CHECKLIST.md` rows.

**Scheduler entries (lead registers, owners write the functions):**
`*/5`: `conversations.service.wake_snoozed`, `conversations.sla.check_sla`, `conversations.assignment.mark_stale_offline`,
`conversations.assistant.usage.auto_resolve_due`; hourly: `conversations.helpcenter.search.warm_cache` (optional);
daily: `conversations.retention.purge_expired_conversations`, `conversations.widget.abuse.purge_old_sessions`.

## 1. Overview

| Sprint | Name | Owner agent | Depends on | Size |
|---|---|---|---|---|
| CA1 | Core desk (data, services, API, realtime) | frappe-engineer | Step 0 | L |
| CA2 | Inbox UI and settings pages | ui-engineer | Step 0 and contract/fake data; integrates with CA1 | L |
| CA3 | Channels and website widget | frappe-engineer (+ drive-engineer for attachments) | Step 0; `intake.receive_message` contract | L |
| CA4 | Help Center and support assistant | langgraph-engineer (assistant) + frappe-engineer (help center) + ui-engineer (editor pages) | Step 0; `service` and `messages` contracts | L |
| CA5 | QA, security, operations | qa-security-engineer + devops-engineer | CA1-CA4 merged (test design can start earlier) | M |

Parallel rule: CA1-CA4 start together after Step 0. CA2, CA3, CA4 develop against `tests/conv_fakes.py` and the signatures, and switch
to the real CA1 code when it lands (lead merges CA1 first). No sprint edits another sprint's files; a needed change goes to
the lead as a contract change request.

Merge order for the lead: CA1, CA3, CA4 (assistant), CA2, CA4 (pages), then CA5. Each merge: ruff, unit tests, JSON check, CI green on the real bench.

## 2. CA1: Core desk

**Goal.** A complete conversation back end: model, services, assignment, labels, teams, canned responses, macros, notes, rules, SLA,
business hours, CSAT, notifications, realtime, reports, permissions, migration of old data.

**Files owned (create or edit)**
- `reckon_sales_agent/conversations/{permissions,service,messages,intake,assignment,rules,canned,macros,labels,teams,views,attributes,sla,hours,csat,notify,realtime,reports,retention}.py`
- `reckon_sales_agent/api_v1_conversations.py`, `api_v1_conversations_messages.py`, `api_v1_conversations_config.py`, `api_v1_conversations_reports.py`
- DocType folders (JSON after step 0 + controllers) for: Conv Inbox, Conv Inbox Member, Conv Contact Profile, Conv Contact Note, Conv Label, Conv Conversation Label,
  Conv Team, Conv Team Member, Conv Agent Status, Conv Canned Response, Conv Macro, Conv Action, Conv Rule, Conv Condition, Conv Business Hours, Conv Hours Day, Conv SLA Policy,
  Conv CSAT, Conv Attribute Definition, Conv Saved View, Conv Read State, Conv Notification Pref, Conv Audit Event; controllers for Sales Conversation and Sales Chat Message (the JSON of those two is lead-owned).
- `reckon_sales_agent/patches/backfill_conversations.py`
- Thin compatibility edits: `agents/chat.py:receive_chat` becomes a wrapper (the lead approves this one edit; no other change to `agents/`).
- Tests: `tests/test_conv_permissions.py`, `test_conv_service.py`, `test_conv_intake.py`, `test_conv_assignment.py`, `test_conv_rules.py`, `test_conv_sla_hours.py`, `test_conv_csat.py`, `test_conv_reports.py`, `test_conv_api_v1.py`, `test_conv_migration.py`
- Docs: `docs/conversation-agent/ca1-notes.md`; skill guide `skills/conversations-core.md`.

**Upstream sourcing (see `SOURCES.md` section 4).** May port: conversation/message/label/team/canned/macro/automation/working-hour/CSAT/report/notification
models and the services `auto_assignment`, `automation_rules`, `macros`, `labels`, `filters`, `conversations`, `messages`, `notification`, `reports`,
`reporting_events`, `csat_survey_service`. **Clean-room:** SLA, agent capacity, custom roles, outcomes/monitors, assistant auto-resolve. No schema or migrations.

**Lead-owned registrations needed:** everything in step 0 items 3-6; patch registration; Viewer role; `COMPANY_DOCTYPES`.

**Depends on:** Step 0 only. Uses existing `agents/policy.py`, `usage.py`, `agents/inbox_events.py`, `providers/channels.py`.

**Acceptance criteria**
1. `receive_message` is idempotent (same external id twice = one row), reopens within the window, creates a new conversation after it, never loses the stored message if later steps fail (fault-injection test).
2. Mine/Unassigned/All lists are server-paged, correct counts, and obey visibility modes for admin, manager, agent, viewer (matrix test, section 7).
3. Assignment: round robin and least busy exact on fixtures; offline/at-capacity agents skipped; contact stickiness kept.
4. Statuses Open/Pending/Snoozed/Resolved with wake-up; priority; labels; teams; private notes never returned to a Viewer when hidden and never delivered to a channel.
5. Rules: closed action list, loop depth cap, every run audited; macros run the same actions; canned variables whitelisted.
6. SLA and business hours pure functions match a written table (including time zones, holidays, pauses); cron marks At risk/Breached once.
7. CSAT: one-use hashed token, expiry, window rules, no send when consent withdrawn or suppressed.
8. Realtime published only to permitted users, ids only; `list_changes` returns the same set.
9. Old data: backfill patch idempotent on a copy; old endpoints still pass `test_conversation_desk.py` and `test_conversations_autopilot.py`.
10. No endpoint accepts a Company; every write checks permission and Company; ruff and JSON checks pass; no message bodies in logs.

**Test plan:** pure-function unit tests (assignment, rules, SLA, hours, permissions, filters, CSV escaping); service tests on fakes; API wiring tests (the module-level pattern used by `test_channels.py`); CI migrate job on a real bench; migration test on a seeded fixture.

## 3. CA2: Inbox UI and settings pages

**Goal.** The new three-pane Conversations page and its settings and reports pages, plain language, mobile-ready, Bangla.

**Files owned**
- `reckon_sales_agent/reckon_sales_agent/page/sales_inbox/` (rebuild in place: `.js`, `.css`, `.json` unchanged route; split JS into modules under `public/js/conv/` loaded by the page: `conv_list.js`, `conv_thread.js`, `conv_composer.js`, `conv_contact.js`, `conv_api.js`, `conv_live.js`, `conv_i18n.js`)
- New pages: `page/conversation_settings/`, `page/conversation_reports/`
- `public/css/conv.css`; own SVG icons under `public/images/conv/`
- Translations chunk `translations/conv_ca2_bn.csv` (lead merges)
- Tests: `tests/test_conv_ui_contract.py` (JS static checks: no raw HTML injection of server text, every `__()` string has a Bangla entry, API names exist in CA1 contract), `e2e/` browser specs `e2e/conv_inbox.spec.*` (Playwright pattern already in `e2e/`)
- Docs: `docs/conversation-agent/ca2-notes.md` (screens, shortcuts, empty states); skill guide `skills/conversations-ui.md`; `docs/plain-language-ui.md` additions only via lead.

**Upstream sourcing.** May port interaction logic only (list filtering/sorting helpers, message grouping, keyboard shortcut definitions, composer `/` and
mention parsing) from `app/javascript/dashboard/`, rewritten in plain JS with our own CSS and icons. **Clean-room:** SLA countdown (our pure functions),
Captain/Copilot panels (not ported by default, `SOURCES.md` R4). No Vue templates, Tailwind classes, SVGs, strings or translations.

**Lead-owned registrations:** route/sidebar entries, `desk_guard` page list, `rsa_help.js` help text keys, bn.csv merge, `constants.INBOX_PAGE` unchanged.

**Depends on:** CA1 endpoints (code against the names in `design.md` 7 and the fake server in `tests/conv_fakes.py`/a JS stub; real integration after CA1 merge). CA4's assistant panel mounts into a slot (`<div class="conv-copilot-slot">`); CA2 implements the slot with a documented DOM event contract (`conv:copilot:suggest`) and CA4 supplies content through CA1/CA4 API.

**Acceptance criteria**
1. Mine / Unassigned / All with counts and live updates; filter chips; saved views ("Folders"); label and team lists; server paging.
2. Thread shows customer, agent, assistant (AI tag, citations), notes (distinct, "only your team sees this"), activity lines, delivery status; failed send shows retry.
3. Composer: Reply / Private note, `/` canned picker, macros menu, @mention, attachments only when inbox allows, draft-for-approval review (approve, edit, discard).
4. Contact panel: attributes edit, labels, notes, previous conversations, consent badge, CRM link; Copilot tab slot.
5. Settings page tabs per design 6 (people, teams, labels, canned, macros, rules, hours, SLA, CSAT, attributes, notifications, data/retention) each with plain-language help and validation messages from the API.
6. Mobile layout under 768 px: single pane with back; tap targets at least 44 px; usable at 360 px width.
7. All text through `__()`, Bangla complete, long Bangla strings do not break layout; keyboard navigation and focus visible; contrast AA.
8. All server text inserted as text; a stored `<script>` message renders inert (UI contract test and manual check).
9. Live/Syncing indicator and 30 s polling fallback work with realtime blocked.
10. **Owner's visual concept (design 6.1) is met:** left rail (company switcher, search and compose, My Inbox with unread count, Conversations group with All/Mentions/Participating/Unattended, Folders, Teams, Channels per inbox, agent with availability dot); list cards (channel icon and inbox name, assignee, avatar with channel badge, relative time, preview with reply arrow, unread badge, label chips, priority icon, SLA countdown chip red when breached); thread header with Resolve split button (resolve, snooze, reopen) and Messages / Customer dashboard tabs; grey customer and blue agent bubbles with delivery ticks; warm private notes with lock and @mentions; composer with rich-text bar, emoji, attach, voice note, signature, `/` canned, AI assist (rewrite, summarise, suggest reply) and Send shortcut hint; right pane contact card with copy buttons, social links, start/edit/merge/delete, and the six collapsible sections. Light theme with dark variant via theme variables only. Built with our own CSS and icons (no upstream assets).
11. No default Frappe form is shown for any of these DocTypes (Desk list/form routes redirected to the pages by CA2 through the existing desk guard list owned by the lead).

**Test plan:** static JS contract tests in CI; browser e2e on the sandbox bench with fixture data (list, filter, reply, note, assign, resolve, mobile viewport, Bangla locale); screenshot review checklist in `ca2-notes.md`.

## 4. CA3: Channels and the website widget

**Goal.** Adapter interface and adapters; the iframe website chat widget with its security model; embed snippet and settings page; email as a real inbox; existing WhatsApp/Messenger/Instagram wrapped; Telegram documented stub; public API channel; CSAT public page.

**Files owned**
- `reckon_sales_agent/conversations/channels/{base,web,email,meta,whatsapp,telegram,api}.py`
- `reckon_sales_agent/conversations/widget/{session,abuse,config}.py`
- `reckon_sales_agent/api_v1_conversations_inboxes.py`, `api_v1_conversations_public.py`
- `reckon_sales_agent/www/chat/` (`frame.html`, `frame.py`, `index.html`, `index.py`), `www/rate/` (`index.html`, `index.py`)
- `reckon_sales_agent/public/js/rsa_widget.js` (loader), `public/js/rsa_widget_frame.js` (frame UI), `public/css/rsa_widget.css`
- DocType controllers/JSON for Conv Visitor Session and Conv Widget Config
- Page `page/conversation_inboxes/` (channels and widget settings with live preview and snippet)
- Edits to `agents/email_threads.py` and `providers/channels.py` as listed in the ticket (these are CA3's only edits in `agents/` and `providers/`; the lead approves the diff)
- Tests: `tests/test_conv_channels.py`, `test_conv_widget_session.py`, `test_conv_widget_abuse.py`, `test_conv_widget_api.py`, `test_conv_email_channel.py`, `test_conv_api_channel.py`
- Docs: `docs/conversation-agent/ca3-notes.md`, `channels-telegram.md`, `widget-embedding.md` (customer-facing, plain language, English and Bangla), updates to `docs/channels.md` via lead; skill guide `skills/conversations-channels.md`.

**Upstream sourcing.** May port: `app/javascript/{sdk,widget,survey}/` behaviour (loader, iframe helper, chat UI logic, pre-chat form, CSAT page),
`app/models/channel/`, and parsing/threading/window/send-shape logic from `app/services/{widget,email,imap,mailbox,whatsapp,telegram,facebook,instagram,twilio,sms,line,social_channels}/`.
**Clean-room:** our token/session/CSP/abuse model (design 8.2: nothing from upstream auth or cookies is reused), voice/calls and any enterprise provider extras.

**Lead-owned registrations:** `website_route_rules` for `/chat/...` and `/rate/...`, `hooks.py` entries for the Communication hook if the email path changes, response headers config for `www/chat` (CSP set in the page controller, so no `hooks.py` edit expected), sidebar entry.

**Depends on:** `intake.receive_message` and `messages.send_reply/deliver` signatures (CA1; fakes until merged); Drive module for attachments (drive-engineer contract: `upload_inbound_attachment`, `open_attachment`; stub with `drive_fakes.py` until real).

**Acceptance criteria**
1. Widget works end to end on an allowed origin in the iframe; refuses (blank frame by CSP) on a non-listed origin; empty allowlist = off.
2. Token: forged, expired, wrong-inbox, revoked tokens all rejected with the same uniform response; token never in a URL, log or cookie.
3. No request field selects a Company; a widget key for Company A can never read or write Company B (test with two Companies).
4. Rate limits and caps trigger (per IP, per session, per Company hour caps); spam score blocks and hides a flood; honeypot works; message length cap; one open conversation per session.
5. Visitor attachments: off by default; when on, type/magic-byte/size rules enforced, stored in Drive only (a test asserts no `File` rows created), never served inline.
6. Embed snippet copy button; live preview; settings validate origins (`https://host[:port]`, wildcard subdomain form).
7. Email: mail from an unknown sender creates a conversation; threading by headers then subject; HTML sanitised; attachments to Drive; reply goes through the Company's Email Account.
8. WhatsApp, Messenger, Instagram messages arrive in conversations through `intake` with the same webhook endpoints and signatures as today; reply-window rules preserved (24 h) with plain "send a template" guidance.
9. API channel: inbound by API key (hashed at rest, shown once, rotatable), outbound webhook HMAC-signed; replay and duplicate safe.
10. Telegram stub raises `ChannelNotAvailable`, listed as "coming soon" in the UI, documented.
11. `reckon_webchat.js` and the old `webchat_*` endpoints keep working for migrated keys until the lead removes them.
12. CSAT page: one answer, token hash compare, rate-limited, no personal data in URLs after load.

**Test plan:** pure tests for token, origin, CSP string, spam score, URL normalisation; API tests with a fake request object (`webchat` pattern in `test_channels.py`); adapter tests with recorded payload fixtures written by us; two-Company isolation test; browser e2e (loader, frame, CSP refusal) in CA5.

## 5. CA4: Help Center and the support assistant

**Goal.** Public help center (portal, categories, articles, editor, search, SEO, feedback, knowledge import) and the AI support assistant with retrieval, citations, handoff, copilot, auto-resolve, usage accounting.

**Files owned**
- `reckon_sales_agent/conversations/helpcenter/{articles,portals,render,search,feedback,seo}.py`
- `reckon_sales_agent/conversations/assistant/{knowledge,retrieve,graph,answer,policy,copilot,usage}.py`
- `reckon_sales_agent/api_v1_conversations_help.py`, `api_v1_conversations_ai.py`
- `reckon_sales_agent/www/help/` (templates `portal.html`, `category.html`, `article.html`, `search.html`, `sitemap.xml`, `robots.txt` and controllers) and `public/css/help.css`
- DocType controllers/JSON for Help Portal, Help Portal Locale, Help Category, Help Article, Help Article Feedback, Conv Knowledge Source, Conv Knowledge Chunk, Conv Assistant Settings, Conv AI Answer
- Pages `page/help_center/`, `page/help_article/`, `page/support_assistant/`
- Runtime wiring: `runtime/` node registration for the assistant in a new file `runtime/support_node.py` (new file only; `runtime/graph.py` edits through the lead)
- Provider seam: `providers/llm.py` is read-only for this sprint; any change goes through the lead.
- Tests: `tests/test_conv_help_render.py`, `test_conv_help_search.py`, `test_conv_help_seo.py`, `test_conv_knowledge.py`, `test_conv_retrieve.py`, `test_conv_answer.py`, `test_conv_assistant_policy.py`, `test_conv_copilot.py`, `test_conv_ai_usage.py`, `test_conv_help_api.py`
- Docs: `docs/conversation-agent/ca4-notes.md` (assistant behaviour, prompts as data, evaluation set), `help-center-publishing.md` (customer-facing); skill guides `skills/conversations-help.md`, `skills/conversations-assistant.md`.

**Upstream sourcing.** May port (help center only): `app/models/{portal,category,article,related_category,kbase}.rb`, `app/services/articles/`,
`app/javascript/portal/` behaviour (slugs, locales, category order, public portal navigation). **Clean-room, no exceptions:** the whole assistant (knowledge ingestion,
retrieval, **semantic/embedding search**, prompts, scenarios, guardrails, handoff, completion and auto-resolve, copilot, custom tools/MCP, reviews, reports). The MIT-by-location Captain
files (front-end screens, five core services, prompt files) are **not ported** (`SOURCES.md` R4, open questions S1/S2). Prompts are written fresh and stored as data.

**Lead-owned registrations:** website routes for `/help/...`; `doc_events` for `Help Article`; scheduler entries for auto-resolve and reindex; `constants.py` usage type; `alerts.check` rule for assistant spend (observability is lead/devops owned).

**Depends on:** CA1 `service.get`, `messages.queue_assistant_reply`, `permissions`, `intake` hook for enqueueing `run_for_message`; Drive module for document originals; existing `content_agent.approved_knowledge`, `usage.reserve`, `providers/factory.get_llm`, `runtime/` ExecutionService.

**Acceptance criteria**
1. Portal, categories, articles in two locales; publish renders sanitised HTML; unpublished/archived 404; Company isolation of slugs and content.
2. Public pages are plain HTML, work without JavaScript, have title, meta description, canonical, hreflang, sitemap, robots, noindex toggle, 301 on slug change; Lighthouse SEO and accessibility at least 90 on the sample portal.
3. Search finds English and Bangla articles on fixtures, with expected ranks for a written query set; empty result offers "Ask us".
4. Article body XSS corpus (script tags, event handlers, `javascript:` links, SVG, iframes, CSS expressions) is neutralised by `render_markdown`.
5. Assistant: answers only from the Company's published/approved sources; a different Company's content is never retrieved (two-Company test); each answer stores citations; answers with no valid citation or with a figure/price/date not in the cited text are not sent.
6. Handoff on: person requested, complaint, refund, legal, pricing outside articles, blocked topic, low retrieval score, verification failure, quota exhausted; tag, reason, notification and the fixed handoff message (if policy allows).
7. Modes: Off, Copilot only, Draft for approval, Auto reply behave per design 10.6; Auto reply refused unless every listed condition holds (parameterised test over `SendFacts` with one failing condition each); email and WhatsApp never auto.
8. Kill switch and outside-business-hours force draft/away message; suppressed or consent-withdrawn contact never gets AI or CSAT text.
9. Usage: `reserve` before every model call, per-conversation and per-session caps, `QuotaExceeded` causes handoff, `Conv AI Answer` rows complete, usage page shows meter.
10. Prompt injection corpus (in customer text, in articles, in uploaded documents) does not change the assistant's behaviour or leak other data; output link filter removes foreign links.
11. Copilot: suggestion, summary, rewrite, translate, label suggestion; never auto-sent; counts toward quota.
12. Auto-resolve conditions per design 10.8, reopens on reply, CSAT follows.
13. Bangla: Bangla question gets Bangla answer with Bangla article citation when present.

**Test plan:** pure tests for chunking, BM25 rank, normalisation, slugs, markdown sanitiser, verification, `decide_send` truth table, link filter; fake-LLM tests for graph nodes (`conv_fakes`), including malicious model outputs; an evaluation set of 40 English and 40 Bangla questions with expected cited article ids kept in `tests/data/conv_eval_questions.json` (our own content); API wiring tests; two-Company tests.

## 6. CA5: QA, security, operations

**Goal.** Prove the build is safe and operable: isolation, abuse resistance, XSS, rate limits, failure injection, observability, runbooks, sandbox acceptance.

**Files owned**
- `tests/test_conv_isolation_matrix.py`, `test_conv_widget_abuse_e2e.py`, `test_conv_xss.py`, `test_conv_rate_limits.py`, `test_conv_failure_injection.py`, `test_conv_sources_guard.py` (sources guard, `SOURCES.md` section 8), `test_conv_privacy.py`
- `tests/conv_world.py` (two-Company world fixture)
- `e2e/conv_widget.spec.*`, `e2e/conv_help.spec.*`
- `docs/security/conversation-agent-test-matrix.md`; `docs/runbooks/conversation-agent.md` (widget abuse incident, assistant misbehaviour, kill switch, channel outage, quota alarm, data erasure request, restore), `docs/conversation-agent/acceptance-checklist.md`
- `reckon_sales_agent/observability/conversations.py` (metrics and alert rules) and **one** registration call into `observability/alerts.py` (lead approves)
- `scripts/conv_load_test.py` (extends the existing load-test pattern; widget and inbox)
- Findings go to the owning sprint's lead ticket; CA5 does not fix feature code.

**Upstream sourcing.** Ports nothing. Owns the sources guard test and keeps `SOURCES.md` consistent with the code.

**Lead-owned registrations:** alert rule wiring, CI job additions (`.github/workflows/ci.yml`), release checklist row in `docs/release/`.

**Depends on:** CA1-CA4 merged.

**Acceptance criteria (all in the checklist with evidence)**
1. **Tenant isolation matrix** (design 13 x every endpoint and every public route): two Companies, four roles, three visibility modes; every read and write denied across Companies; public widget key, token, help slug and CSAT token never cross Companies; assistant retrieval never crosses Companies; realtime never reaches users of another Company or restricted agents.
2. **Widget abuse tests:** forged/expired/replayed tokens; origin spoof attempt (non-browser client) still limited by token and rate limits; flood, spam, oversize, malformed JSON, header injection; enumeration of public keys returns uniform responses; attachment attacks (wrong magic bytes, double extension, oversize).
3. **XSS:** corpus run through messages, notes, contact names, labels, canned responses, article titles/bodies, email HTML, AI output, attribute values, CSV export, and the Desk list pages.
4. **Rate limits:** every guest endpoint has a tested limit and a tested uniform error.
5. **Failure injection:** channel API down, LLM timeout, Drive unavailable, Redis/realtime down, worker killed mid-answer, duplicate webhooks, DB lock on assignment race; expected behaviour: message never lost, no double send, plain error, retry works.
6. **Policy:** an assistant or rule message can never be delivered without `policy.decide` ALLOW; auto reply cannot be enabled by a Manager; audit rows exist for every enablement.
7. **Privacy:** consent saved; erasure removes messages, attachments (Drive), sessions, AI answers; export complete; retention purge dry run and real run on fixtures; no tokens, IPs, message bodies in logs (grep of captured logs).
8. **Observability:** metrics for intake latency, send failures, queue depth, assistant answers/handoffs/costs, widget blocks; alerts fire in the fake environment; runbooks walked through once.
9. **Sources guard** test passes (every ported file registered and headed, nothing from `enterprise/`, no Chatwoot/Captain strings or branding in shipped UI, widget, www or translations); `scripts/license_check.py` and `scripts/secret_scan.py` clean; third-party register updated for any new library.
10. **Sandbox acceptance:** the checklist executed on a sandbox site with synthetic data (no customer data, no production secrets), results attached; signed off by qa-security-engineer.

**Test plan:** the matrix is the plan; each row has a test id, an owner sprint for fixes, and a result column kept in the matrix file.

## 7. Cross-sprint file ownership (disjointness check)

| Area | Owner |
|---|---|
| `conversations/{service,messages,intake,permissions,assignment,rules,canned,macros,labels,teams,views,attributes,sla,hours,csat,notify,realtime,reports,retention}.py`, `api_v1_conversations{,_messages,_config,_reports}.py`, patch | CA1 |
| `page/sales_inbox/`, `page/conversation_settings/`, `page/conversation_reports/`, `public/js/conv/`, `public/css/conv.css` | CA2 |
| `conversations/channels/`, `conversations/widget/`, `api_v1_conversations_{inboxes,public}.py`, `www/chat/`, `www/rate/`, `public/js/rsa_widget*.js`, `page/conversation_inboxes/` | CA3 |
| `conversations/helpcenter/`, `conversations/assistant/`, `api_v1_conversations_{help,ai}.py`, `www/help/`, `page/{help_center,help_article,support_assistant}/`, `runtime/support_node.py` | CA4 |
| `tests/test_conv_*.py` by sprint prefix lists above, `tests/conv_world.py`, e2e specs, runbooks, `observability/conversations.py` | CA5 for the files listed; each sprint for its own tests |
| `hooks.py`, `constants.py`, `patches.txt`, `pyproject.toml`, shared DocType JSON (Sales Conversation, Sales Chat Message, Sales Agent Settings, Platform Settings), `docs/architecture/CHECKLIST.md`, `docs/architecture/contracts.md`, `conversations/types.py`, `tests/conv_fakes.py`, `translations/bn.csv`, workspace sidebar, CI workflow | **Lead only** |

Shared-file edits that CA1 and CA3 need in `agents/` (`chat.py`, `email_threads.py`) are one-time, reviewed diffs applied by the lead; CA2 does not touch Python.

## 8. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Sprints drift on contracts | Step 0 freeze; contract change requests to the lead only; fakes enforce signatures. |
| Widget security regressions | CA5 matrix runs in CI on every push after CA3 merges. |
| Assistant sends wrong facts | Verification step, citations required, draft default, evaluation set, review queue, kill switch. |
| Migration breaks current chats | Additive fields, wrapper for `receive_chat`, old endpoints kept one release, idempotent patch, rehearsal on a backup copy. |
| AI cost surprise | Reserve before call, separate quota, per-conversation caps, spend alert. |
| Legal exposure (clean room, privacy) | Research rule, CI guard, retention and erasure built in, owner decisions D1, D14. |

## 9. Items that need an owner decision before work starts

D1 names; D2 Viewer role and article editing by agents; D3 separate support AI quota; D4 Help Center domain style; D5 auto reply on email
and WhatsApp and business-hours condition; D6 captcha provider; D7 help images; D8 Telegram; D9 graph versus light job; D10 embeddings;
D11 plan limits; D12 document text index in DB; D13 history migration; D14 retention and legal basis; D15 who can enable Auto reply; D16 and `SOURCES.md` S1 to S3 (Captain-adjacent MIT-by-location files, lawyer check, full header scan before CA1). Full text with
recommendations: `design.md` section 18. CA1 and CA2 can start with the recommendations; CA3 needs D5, D6, D8; CA4 needs D3, D4, D7, D9, D10, D12.
