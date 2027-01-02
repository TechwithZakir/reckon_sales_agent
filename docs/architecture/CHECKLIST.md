# Extended Sales Agent: implementation checklist

Source: `docs/Extended_SalesAgent.docx` (blueprint v1.0, December 2026).
This file is the single progress record. **Update it whenever a task or a phase is completed**
(tick the box, add the date and commit SHA). Only the lead session edits it.

Standing decisions
- Tenant = Frappe `Company`, scoped by the existing `crm_tenancy` / `tenant.py` / platform tenant hooks. No new tenant model.
- Frappe is the system of record. LangGraph runs agents; it holds no business records.
- Google Drive is the only persistent store for customer media.
- Work is pushed to `main` (no PR flow). Two developer sessions work in parallel on disjoint files.

Status legend: [ ] open, [x] done (date, commit)

## Phase 0: Repository audit and architecture baseline
Track A (audit and decisions)
- [x] `docs/architecture/audit.md`: DocTypes, agents, providers, jobs, permissions, tenancy, tech debt
- [x] `docs/architecture/gap-analysis.md`: blueprint vs repo
- [x] `docs/architecture/architecture.md`: target architecture and diagram
- [x] ADR-001 Frappe is the system of record
- [x] ADR-002 LangGraph is the orchestration engine (wraps existing agents)
- [x] ADR-003 Frappe RQ is the job entry point
- [x] ADR-004 Google Drive is the only persistent media store
- [x] ADR-005 Provider adapter and model registry
- [x] ADR-006 Tenant isolation (documents the existing Company model)
- [x] ADR-007 Human approval and execution policy (builds on `agents/policy.py`)
- [x] ADR-008 Canva integration strategy
- [x] ADR-009 Temporary media processing
- [x] ADR-010 Development governance and release controls
Track B (governance and scaffolding)
- [x] `CLAUDE.md`
- [x] `.claude/agents/*.md` (roles from blueprint 11.5)
- [x] `.github/pull_request_template.md` and `CODEOWNERS`
- [x] `THIRD_PARTY_SOURCE_REGISTER.md`, `THIRD_PARTY_NOTICES.md`, `skills/` scaffold with README
- [x] Backlog: epics RSA-EPIC-01..12 with issues (`docs/architecture/backlog.md`)
Lead
- [x] Contracts frozen: `docs/architecture/contracts.md` (agent I/O, graph state, provider interface, Drive storage contract, DocType ownership, errors)
- [ ] Owner approves contracts (gate), then Phase 0 closed
- Gate: contracts approved by the owner (PENDING: `contracts.md` is marked proposed)

## Phase 1: LangGraph foundation
- [x] Dependency added and CI installs it
- [x] Typed graph state and Pydantic agent contracts
- [x] Supervisor graph calling existing Research, Content, Engagement, Analytics agents as nodes
- [x] Media Agent node (real runner wired in Phase 3)
- [x] Checkpointer (kept separate from Frappe records)
- [x] Human approval pause and resume
- [x] RQ start; permission, tenant and budget revalidated in the worker
- [x] Execution record DocType with thread reference and trace ID
- [x] Iteration limit, timeout, cancellation, retry policy
- [x] Tests: pause, resume, worker-restart recovery, no bypass of Frappe rules
- Gate: workflow executes, pauses, resumes and recovers. VERIFIED on sandbox erpdev.reckon.tech 2026-12-09 (8be0165): run completes, cancel works, a run stuck by the earlier thread bug was resumed by the recovery sweep and completed. NOT yet verified on a bench: pause and approval resume (no customer-facing action is wired to the API yet; covered by unit tests only)

## Phase 2: Google Drive storage
- [x] OAuth per Company, encrypted tokens, minimum scope, reconnect and revoke handling
- [x] Root folder selection and folder management
- [x] Upload with idempotency keys, Drive verification, checksum
- [x] Download and reference service
- [x] DocTypes: Media Storage Connection, Media Drive Folder, Media Asset, Media Asset Revision, Media Generation Job, Media Generation Usage, Media Approval, Media Processing Job
- [x] Temporary workspace lifecycle and cleanup worker, orphan reconciliation
- [x] Storage-invariant tests (no media in Frappe File, local disk or other storage)
- Gate: customer media persists only in the customer's Drive. VERIFIED on sandbox 2026-12-09 (66a3b33): real Google consent as zakir@reckon.tech, folder created, upload verified (sha256), retry returned the same file, download identical. Google app still in Testing mode (publish before real tenants)

## Phase 3: Media Studio MVP
- [x] Model and provider registry, routing policy, explicit fallback
- [x] Provider adapters (first image provider chosen before this phase)
- [x] Versioned skills registry (`skills/media/*`)
- [x] Brand profile and reference assets
- [x] Image generation, variations, carousel planning
- [x] Quality and brand checks
- [x] Usage: estimate, reserve, reconcile; budget enforcement
- [x] Approval workflow and Approval Inbox
- [x] Media Studio UI in Frappe Desk
- Gate: generate, review, approve and retrieve a campaign image through Drive. VERIFIED on sandbox 2026-12-09 with the FAKE provider (f44cf95, 42c5d27): job reached needs review, approval uploaded to the zakir@reckon.tech Drive (sha256 recorded), file retrieved through asset_file. NOT yet verified: real OpenAI/Gemini image (no key set; see open items), carousel, variations, budget block, cross-tenant on a second Company

## Phase 4: Video and voice
- [x] Storyboard and scene generation
- [x] Video provider adapters
- [x] FFmpeg pipeline in an isolated process
- [x] TTS, STT and subtitles
- [x] Video quality checks, Drive upload, cost reconciliation
- Gate: approved 10-30 second video asset. VERIFIED on sandbox 2026-12-10 (ba8d23d) with FAKE providers and REAL FFmpeg 6.1.1: storyboard, approval, 2 scenes, voice, assembly, needs review, approval, Drive upload, 264 KB video/mp4 retrieved. NOT verified: a real video vendor (none chosen), real OpenAI TTS/STT (no key), Bangla voice (OpenAI TTS English only), subtitles burn-in or soft fallback on real media, render lock under concurrent jobs, load on the shared server

## Phase 5: Canva and publishing
- [x] Canva Connect eligibility, scopes, export and rate-limit verification (documentation only, conditional go; see canva-gate.md; owner must answer item 6.1)
- [ ] OAuth, create design, store design reference
- [ ] Explicit export creating a new Drive revision
- [ ] Publishing integrations through the existing approval flow
- Gate: exports and publishing follow approval and storage rules

## Phase 6: QA, security and release
- [x] Page-by-page UI test program (5 areas, 5 rounds, fixed and deployed by 2026-12-18; results in `docs/release/release-readiness-2026-12.md` section 8)
- [ ] Tenant isolation, permission, SSRF, prompt injection, malicious upload tests
- [ ] Failure injection (provider, Drive, worker crash, duplicate webhook)
- [ ] Load, migration, backup and restore tests (B4: plan, script fix and read-only server check done 2026-12-18; the restore drill itself not yet run, see `docs/release/b4-restore-rehearsal-plan.md`)
- [x] CI hardening (secret, dependency and licence scans): done 2026-12-18 (B6, CI #551, Security scans #4; see `docs/release/ci-scans.md`)
- [ ] Sandbox acceptance run (blueprint 17.5)
- [ ] Production release approval
- Gate: all release gates pass

## Conversations (support desk, website chat, Help Center, Support assistant)
Source: `docs/conversation-agent/` (design, contracts frozen 2026-12-14, sprint plan, `step0-report.md`). Owner approved D1 to D16 as recommended.
- [x] Step 0 (lead): contracts frozen, `conversations/` stubs and types, `tests/conv_fakes.py`, 34 DocTypes, shared DocType fields, constants, hooks, sidebar, patch slot, third-party notice (2026-12-14; not yet committed)
- [x] CA1: Core desk (data, services, API, realtime, migration patch); built 2026-12-14; live on erpdev and production since 2026-12-16
- [x] CA2: Inbox UI, settings and reports pages; built 2026-12-14, not seen in a browser
- [x] CA3: Channels and website widget; built 2026-12-14, no real channel account tried
- [x] CA4: Help Center and Support assistant; built 2026-12-14, scripted fake model only
- [x] CA5: QA and security test suites, runbook, acceptance checklist; sandbox deploy done 2026-12-14 (erpdev) and browser run found 4 real defects, fixed
- [x] CA6: responsive desktop and mobile UI built; phone/tablet check on the sandbox in progress
- [x] CA7: Support assistant knowledge base and RAG built (fake model; default Anthropic only: keyword search plus Claude rerank through the common integration, no separate key; per-Company modes "Claude reads all articles" and an optional, off-by-default vector search that needs a separate embeddings provider; rework in progress)
- [x] CA8: Support assistant data skills built; Desk screen in progress
- [x] Browser integration run on erpdev 2026-12-16/17 (`docs/conversation-agent/integration-test-results.md`): inbox, widget, rules, hours, rating, Help Center, privacy, Bangla, phone width, keyboard; defects B-1 to B-19 fixed and re-tested
- [x] WhatsApp in the Conversations inbox (WA1-WA5) and per-customer Embedded Signup (ES1-ES4, CA6 banner): deployed 2026-12-16 (7d92401); shared account "Default WhatsApp - RTL" verified unchanged; real send/receive tested on production
- [ ] Open (owner): Meta app secret then wire `before_request` signature hook (`test_es_security` ES4-2 marker), Meta App Review for `whatsapp_business_management` (pack in `docs/conversation-agent/meta-app-review-whatsapp-management.md`), Tech Provider status, wildcard DNS for help centers, Anthropic key then CA7 live eval, real Facebook/Telegram channel checks
- Production: distribution.reckon.tech migrated to ec31a16 on 2026-12-14 with a database backup first; not used in a browser yet
- Gate: `test_conv_*` suites green, tenant matrix and sources guard pass, sandbox acceptance signed off

## Social Content Agent (side-menu group "Social Content Agent")
Source: `docs/content-agent/` (plan, contracts, ai, channels). Built 2026-12-14 by four parallel sessions; nothing run on a bench or in a browser.
- [x] SC1: workflow, calendar, library back end (`content_studio/`, 5 DocTypes, `api_v1_content.py`), exact-revision approval, bridge to the publishing service
- [x] SC2: six pages (hub, calendar, composer, library, ideas, performance), Bangla chunk merged into `bn.csv`
- [x] SC3: AI skills (ideas, per-channel captions, hashtags, repurposer, tone and facts check, weekly plan, replies), Content Metric, best times, `api_v1_content_ai.py`
- [x] SC4: channel adapters (Facebook, Instagram, LinkedIn, X, TikTok, YouTube Shorts), insights, token refresh, plain failures; stubs where app review is needed
- [x] Lead registrations: COMPANY_DOCTYPES, ALLOWED_PAGES, sidebar group, scheduler (`content_studio.items.sync_all`), social account platform options
- [x] Hourly job `content_studio.insights_sync.run_all` pulls channel insights into Content Metric (fake-tested, no real platform called)
- [x] Mobile width check (390 px, all six Content pages on erpdev.reckon.tech, 2026-12-15): no horizontal overflow; Bangla checked by string length only (calendar chips truncate with an ellipsis, other labels wrap); a native speaker has not read it
- [ ] Open: real-channel and browser checks, sandbox acceptance, owner app reviews and keys
- Gate: sandbox migrate and smoke run on erpdev.reckon.tech after the owner says yes

## Media autopilot (Media Studio > Autopilot), 2026-12-23
- [x] One setting per Company (`Media Autopilot Setting`, topics child table) and one item per Company/day/slot (`Media Autopilot Item`, named by that key). Rules in `media/autopilot_rules.py`, run in `media/autopilot.py`, every ten minutes (`autopilot_frappe.run_all`, one job per Company)
- [x] Uses only the existing media and publishing services, in the name of the manager who switched automatic approval on (else the last who saved); permission re-checked every run. Automatic approval is off by default and needs quality status "passed" with no human-review flag and no banned claim
- [x] Without automatic approval the picture waits in the approval queue and the post then waits for a manager in the Approval Inbox
- [ ] Open: not run on a bench or in a browser; pictures only, to Facebook Page and LinkedIn (the publisher refuses Instagram and video)

## Brand logo, 2026-12-23
- [x] Your brand > Logo: use the logo on the Company record, or upload one (PNG/JPEG/WebP by content, 5 MB, redrawn as PNG, saved in the Company's Drive under Brand Assets, audited as `brand_logo_set`)
- [x] "Logo must be on every picture": newly generated pictures and carousel slides now carry it automatically (before: manual step only)
- [x] Videos follow the Brand screen's logo position, width and margin, and a required logo cannot be left off (2026-12-26, 5403adf)
- [ ] Open: resized copies may crop a logo; video logo placement not tried in a browser or with a real FFmpeg render

## Video shapes and background music, 2026-12-23
- [x] Video Studio shapes show ratio and pixel size; 4:5 (720 x 900) added
- [x] Background music (None, Calm, Upbeat, Corporate), composed by the app (`media/video/music.py`), ducked under the voiceover, no charge
- [ ] Open: the music and the FFmpeg mix have not been run with a real FFmpeg or listened to

## Log
| Date | Phase | Note | Commit |
|---|---|---|---|
| 2026-12-09 | 0 | Checklist created | |
| 2026-12-17 | Conv | Per-customer WhatsApp package deployed with backups; CI green (#465, 5,061 tests); F-4/F-5/F-8/F-9 fixes assigned to the Sprint 6 session; remaining items need owner keys or Meta | 6ae1079 |
| 2026-12-09 | 0 | Track A (audit, gap, architecture, ADR-001..010) and Track B (CLAUDE.md, .claude/agents, templates, registers, skills scaffold, backlog) written; contracts.md proposed. Awaiting owner approval | see git log |
| 2026-12-09 | 1, 2 | Runtime (RSA-201..210) and Drive storage (RSA-601..608, API for 609) written by two parallel sessions; hooks, constants, after_migrate registered by lead; ruff clean, 1283 tests pass. Google OAuth client for sandbox created. Bench run pending | see git log |
| 2026-12-09 | 1, 2 | Sandbox bench run found two bugs the mocked tests missed: Drive scope read from an empty field (66a3b33) and checkpoint writes from LangGraph threads on Frappe's single DB connection (8be0165). Both fixed and re-verified on the sandbox | 66a3b33, 8be0165 |
| 2026-12-09 | 3 | Media Studio MVP built by two parallel sessions and registered by lead; migrate on sandbox clean. Sandbox run with fake provider passed. Found: Media Processing Job and Media Drive Folder had company unique (fixed), pages used POST for a GET-only endpoint (42c5d27), routing prefers a real provider with no key so a Brand Profile provider list of fake is needed for smoke runs. Open: google-genai needs google-auth>=2.56 but Frappe pins ~=2.48 (kept Frappe's), cost estimate before submit not wired, sidebar entries not visible after migrate | f44cf95, 42c5d27 |
| 2026-12-10 | 4 | Video and voice built by two parallel sessions, registered by lead. FFmpeg 6.1.1 installed on the shared bench server (owner approved). First real run failed because fakes were placeholder bytes; fixed with a real-media mode and a sanitised technical_detail on failures (ba8d23d). Open: video vendor choice, OpenAI key, Bangla TTS provider, scene clips not stored in Drive | 907a67f, ba8d23d |
| 2026-12-10 | 5 | Canva gate written from official docs: conditional go, build against a fake client; real use depends on whether outside-company Connect integrations are allowed without Canva Enterprise (open item 6.1) | see git log |
| 2026-12-14 | Conversations | Step 0 done by the lead: contracts frozen, stubs, fakes, 34 DocTypes, hooks, sidebar. CA1 to CA4 can start in parallel | see git log |
| 2026-12-14 | Social Content | Plan written; SC1 to SC4 built in parallel and registered by the lead (DocTypes, pages, sidebar group, scheduler, bn.csv). Content tests green locally; other teams' work in the tree still fails some shared tests | see git log |
| 2026-12-18 | 6 | UI test program finished (5 rounds, 130+ bugs, deployed in three steps with backups first); B6 scans green; B4 plan, drill script fix and read-only server check done; drill, B5 acceptance and owner decisions still open | d536fd9 |
| 2026-12-20 | Manual | User manual finished: 9 chapters in `docs/manual/` (light-theme screenshots, sample `MAN-` records on erpdev, bug lists per chapter), built into one Word file in Drive; every section has "What this is for" and "When you would use it". Found and fixed several small UI bugs; open: Inbox list shows 0 rows (C-2), secrets shown in clear in two campaign forms (A1-02/A1-03), "Add Sales Outreach Message" has no Save (C-04), one Bangla row for ADV2-02 | 226853c |
| 2026-12-20 | Guest jobs | Guest-tenant background jobs guard (`job_guard.py`) built and pushed; CI green; not deployed | a1d9641 |
| 2026-12-21 | AI | Live Anthropic test on erpdev (about 400 calls, about $0.88): Support assistant 40/40 English and 39/39 Bangla; one bug found and fixed (Claude 400 on 30 of 66 output schemas, `strict_schema`); per-feature models (`get_llm(company, feature)`). Results in `docs/ai-live-test/`. Needs a deploy to erpdev (the Support assistant is broken there until then) | 6609af6 |
| 2026-12-22 | AI | "Model per feature" table (`Sales Agent AI Feature Model`) added to Platform Settings and Sales Agent Settings; CI green; not deployed. Open: default model opus vs sonnet, owner's call | 9893bf1 |

- [x] Administrator may approve replies only when it has an active Tenant User Assignment and is signed in through the browser; jobs, set_user and API keys still cannot (owner request, 2026-12-26).

- 2026-12-26: the assistant no longer hands over just because it cannot answer. It sends a fixed "tell me more, or ask for a person" text; hand-over stays for a request for a person, sensitive topics, price and own-records questions, caps and AI failures. A sent reply also no longer sticks on "Sending".
- 2026-12-26: a handed-over conversation has a "Let the assistant answer again" button (`service.hand_back`, needs `set_status`, audited).
- 2026-12-26: Support assistant can read a whole website (`admin.crawl_website`, one Web page source per page, max 50, allowed hosts and robots.txt only) and has a "Write it yourself" button; answers per conversation accept 0 = no limit.

- 2026-12-27 (deployed to erpdev and production, with backups): price questions find plural words and the passages that state prices (`ac744f8`); a client connects only their own WhatsApp number and cannot pick an account that is not theirs (`87ba9eb`); a Company can have up to 5 WhatsApp numbers, each with its own inbox (`b971cfd`). Not tried with a real second number.
- 2026-12-28 (deployed to erpdev and production, with backups; the waiting WhatsApp chat was answered and read): a customer who writes again more than a day after a hand-over is answered again, and a weak search match (not about price) goes to the model, which must still cite a passage (`a7b5d96`).
- [x] WhatsApp delivery: no webhook calls after about 16:10 Dhaka on 2026-12-27; receiving again on 2026-12-28 (cause never found; the app's webhook still answers some calls with 403).
- [ ] Security: `enforce_webhook_signature` is not wired into a request hook, so WhatsApp webhook signatures are not checked. Check whether `wa_routing.note_webhook_targets` (receipts, template events) is wired too.
- 2026-12-28 (deployed to erpdev and app.reckon.tech): "Hello, anyone there?" gets a plain greeting instead of a search, so it no longer describes unrelated pages (support-answer 1.4.2).
- 2026-12-28 (deployed to erpdev and app.reckon.tech): a Company with several Facebook Pages gets one Messenger inbox per Page, so a reply leaves from the Page written to (it used to use the first Page). A new inbox starts with the assistant off.
- 2026-12-28 (deployed to erpdev and app.reckon.tech): "tell me about your business" is answered from the home, About, services and modules pages instead of a word search, speaking as "we" (support-answer 1.5.0).
- 2026-12-28 (deployed to erpdev and app.reckon.tech): replies read like a chat assistant (support-answer 1.6.0): direct, conversational, general advice allowed, business facts still only from passages; up to 8 passages plus the company profile.
- 2026-12-28 (deployed to erpdev and app.reckon.tech): the conversation agent works as a sales agent from first hello to close, in automatic and suggested replies; the owner teaches it in Support assistant settings ("Teach your sales agent"). WhatsApp automatic replies per chat per hour raised from 3 to 30.

- [x] 2026-12-29: **Ask before the CRM** (`crm_ask_first`, on by default): autopilot and AI triage no longer approve a lead or add it to the CRM; a person approves in the lead list. Setting aside misfits stays automatic. Deployed 2026-12-29.

- [x] 2026-12-30: **Chat alerts**: bell/phone alerts for chats were never saved (a comment swallowed the insert) - fixed. Email on a new customer chat and on hand-over to a person, each a Company setting (`alert_email_new_chat`, `alert_email_handoff`, on by default). Who gets chats stays configurable: inbox members, default team, automation rules. Deployed 2026-12-30.

- [x] **Inbox fixes and reply style (2026-12-31, deployed).** Agents open shared inboxes and reports; Summary and AI help send the conversation; per-company greeting and Bangla for +880 numbers (`Conv Assistant Settings`). Suggested replies for the team follow the +880 rule too.

- [x] 2027-01-02: **CRM readiness on All leads and contacts**: campaign counts, CRM score and suggestion, Move to CRM for chosen people, possible-duplicate list (`docs/lead-agent/crm-readiness.md`). Not deployed yet.
