# Conversations: Step 0 report (lead pre-work)

Date: 2026-12-14. Done by the lead session. Nothing is committed yet. Result: ruff clean, 2508 unit tests pass (4 skipped, 5 expected
failures, all as before), every `reckon_sales_agent/**/*.json` parses. No migrate or bench run (not available here; CI does it).

## 1. What exists now

| Area | What |
|---|---|
| Contracts | `contracts.md` frozen. `conversations/types.py` holds every dataclass of contracts section 1, plus an "Added at Step 0" block for types the signatures name but did not define (`ConversationFacts`, `ListFilter`, `ConversationFilters`, `SendOutcome`, `RuleSpec`, `SlaSpec`, `HoursSpec`, `HoursDay`, `RawInbound`, `InboxRef`, `ConversationRef`, `VisitorClaims`, `PublicWidgetConfig`, `PortalRef`, `ArticlePublic`, `SearchHit`, `ACTION_NAMES`). `conversations/errors.py`: `ChannelError`, `ChannelNotAvailable`, `InvalidToken`, `QuotaExceeded`. |
| Stubs | 43 modules under `conversations/` (core, `channels/`, `widget/`, `helpcenter/`, `assistant/`, plus `events.py`). Signatures copied from contracts; bodies `raise NotImplementedError`; each docstring names the owning sprint. The seven cron entries and the Help Article hook return at once. Adapter stubs in `channels/*.py` are classes implementing the protocol. |
| Fakes and test | `tests/conv_fakes.py` (clock, channel adapter and registry, Drive, LLM, realtime, `make_inbound`). `tests/test_conv_stubs.py` parses the code blocks of `contracts.md` and fails if a function is missing or its parameter names differ, checks stubs raise, cron stubs return 0, hook targets and route files exist, constants and fakes behave. |
| Shared DocTypes | Sales Conversation: 19 new fields, status now Open/Pending/Snoozed/Resolved. Sales Chat Message: 14 new fields. Both: Viewer read row. All new fields are additive; old rows stay valid (new Selects on messages have no default, so old rows stay empty). Sales Usage Ledger accepts `Support AI Call`. `monthly_support_ai_limit` on Sales Agent Settings (vendor-controlled like the other plan limits, `PLAN_FIELDS` and `PLATFORM_EDITABLE` updated) and Platform Settings (default 300). |
| New DocTypes | 28 Company-owned (`constants.CONV_DOCTYPES`) and 6 child tables (`CONV_CHILD_DOCTYPES`), each with folder, JSON, `__init__.py` and an empty controller. `company` is a required, indexed, read-only Link, never unique. Naming is hash. Permission profiles: config (admin and manager edit, agent and viewer read), work, own (per-user records), system (server-written, people read), private (visitor sessions). `Conv Assistant Settings.auto_reply_enabled` is permission level 1 (admin only, D15). |
| Constants | `USAGE_SUPPORT_AI`, limit field and default, `VIEWER_ROLE` (also in `SAAS_ROLES`, so `install.setup_roles` and the role fixture create it, and a `Viewer` profile maps to it), `CONV_REALTIME_EVENT`, page constants, `ALLOWED_PAGES`. |
| Hooks | Tenant query and permission hooks for all new DocTypes (through `_CONV_QUERY` and `_CONV_PERMISSION`, the one place CA1 swaps in `conversations.permissions`). `Help Article.on_update` to `conversations.events.on_help_article_update`. Routes `/chat/<public_key>`, `/chat/<public_key>/frame`, `/rate/<token>`, `/help/<portal>` and `/help/<portal>/<path:rest>` to `www/chat`, `www/chat/frame`, `www/rate`, `www/help` stubs that answer 404. Scheduler: the four five-minute jobs (under the key `0-59/5 * * * *`, because an existing test pins the `*/5` line), `warm_cache` hourly, retention and session purge daily. |
| Pages and sidebar | Placeholder Desk pages `conversation-settings`, `conversation-reports`, `conversation-inboxes`, `help-center`, `help-article`, `support-assistant` (so the sidebar links exist and `desk_guard` passes them). New sidebar group "Conversations" with Help Center, Support assistant, Chat and channels, Conversation settings, Conversation reports. The `sales-inbox` page and its "Inbox" entry are unchanged (Viewer added to its roles). |
| Patch slot | `patches/backfill_conversations.py` no-op, registered in `patches.txt` (post model sync). |
| Translations | Empty chunk files `translations/conv_ca2_bn.csv`, `conv_ca3_bn.csv`, `conv_ca4_bn.csv`; the lead merges them into `bn.csv`. |
| Notices | `THIRD_PARTY_NOTICES.md` carries the Chatwoot MIT notice; `THIRD_PARTY_SOURCE_REGISTER.md` has the register row. No file is ported yet. |
| Docs | `design.md` 18.1 records D1 to D16 as accepted (feature "Conversations", AI "Support assistant", never "Captain"); `contracts.md` and `sprint-plan.md` status lines; `CHECKLIST.md` section and log row. |

## 2. File ownership per sprint (plan section 7, with the fixes found)

| Area | Owner |
|---|---|
| `conversations/{permissions,service,messages,intake,assignment,rules,canned,macros,labels,teams,views,attributes,sla,hours,csat,notify,realtime,reports,retention}.py`, `api_v1_conversations{,_messages,_config,_reports}.py`, `patches/backfill_conversations.py`, controllers of Sales Conversation and Sales Chat Message, DocType folders for the CA1 list in plan 2 | CA1 |
| `page/sales_inbox/`, `page/conversation_settings/`, `page/conversation_reports/`, `public/js/conv/`, `public/css/conv.css`, `public/images/conv/`, `translations/conv_ca2_bn.csv` | CA2 |
| `conversations/channels/`, `conversations/widget/`, `api_v1_conversations_{inboxes,public}.py`, `www/chat/`, `www/rate/`, `public/js/rsa_widget*.js`, `public/css/rsa_widget.css`, `page/conversation_inboxes/`, controllers and JSON of Conv Visitor Session and Conv Widget Config, `translations/conv_ca3_bn.csv` | CA3 |
| `conversations/helpcenter/`, `conversations/assistant/`, **`conversations/events.py` (body)**, `api_v1_conversations_{help,ai}.py`, `www/help/`, `public/css/help.css`, `page/{help_center,help_article,support_assistant}/`, `runtime/support_node.py` (new file), controllers and JSON of the nine CA4 DocTypes, `translations/conv_ca4_bn.csv` | CA4 |
| `tests/test_conv_*.py` of each sprint (names in the plan), CA5's files, `tests/conv_world.py`, e2e specs, runbooks, `observability/conversations.py` | each sprint for its own; CA5 for the listed files |
| `hooks.py`, `constants.py`, `patches.txt`, `pyproject.toml`, `install.py`, shared DocType JSON (Sales Conversation, Sales Chat Message, Sales Agent Settings, Platform Settings, Sales Usage Ledger, **Conv Inbox**), `workspace_sidebar`, `translations/bn.csv`, `CHECKLIST.md`, `contracts.md`, `conversations/{types,errors}.py`, `tests/conv_fakes.py`, `tests/test_conv_stubs.py`, CI workflow, `THIRD_PARTY_*`, `desk_guard` page list | **Lead only** |

Fixes to the plan's table:
1. **Conv Inbox JSON** was claimed by CA1 (doctype) and CA3 (channel fields). It is now lead-only after Step 0; CA1 and CA3 send field requests to the lead.
2. **`conversations/events.py`** did not exist in the plan (the `Help Article` hook needs a function with the `(doc, method)` shape). The lead created the stub; CA4 owns the body.
3. **Cron functions not in `contracts.md`**: `helpcenter.search.warm_cache`, `widget.abuse.purge_old_sessions`, `retention.purge_expired_conversations`. They are now stubs; owners keep the names.
4. **Pages**: the lead created placeholder files in the six new page folders so the sidebar works. The page owner overwrites `.js` and `.json` freely (still no edits to another sprint's folder).
5. **DocType JSON after Step 0** (plan item 4 left it vague): the owner of a DocType (list in plan sections 2 to 5) may edit its JSON and controller; shared DocTypes and Conv Inbox stay lead-only. A new field on a DocType the sprint does not own is a lead request.
6. `desk_guard` needs no list edit: it reads `ALLOWED_PAGES` and `ALLOWED_DOCTYPES`, which already include the new names. CA2 later redirects Desk list routes.

## 3. Decisions recorded

D1 to D16 accepted as recommended (`design.md` 18.1). Choices the lead made on top of that: placeholder support AI limit 300 a month; the new `Viewer` role profile maps to the Viewer role only (no CRM role); Conv Widget Config `public_key` and `show_assistant_label` are read-only; the Conv Action `action` field is a Select of the closed list (design 5.4) while Conv Condition `field` and `operator` are free Data validated in code; Conversations stubs use the same five-minute beat as the existing chat reminder.

## 4. What the plan got wrong or left open

1. **No unique fields allowed.** `design.md` 4.2 says "unique with company" for Contact Profile (`prospect`), Agent Status (`user`), Canned Response (`short_code`), Conv Conversation Label pair, Help Category slug and others. The tenant matrix test fails any `unique` field outside a reviewed list, and a plain unique column would be site-wide anyway. Step 0 therefore adds search indexes only. **CA1/CA4 must enforce each uniqueness in code, under a lock or with a composite DB index added by a patch**, and test the race. Two keys are site-wide by design: `Conv Widget Config.public_key` and `Help Portal.slug` (portal lookup has no Company); for both, enforce in code and consider a unique index in a patch.
2. **`Sales Chat Message.external_id` is `unique=1` site-wide** (old, reviewed). Design 5.1 wants idempotency per `(company, channel, external_id)`. Two Companies receiving the same external id would collide. CA1 must build the key with the Company inside it (as the tenant-matrix note already requires), or the lead changes the field.
3. **Permission hooks.** The plan says to point hooks at `conversations.permissions`. That module is a stub; wiring it would break every list view. The generic tenant functions are used and `_CONV_QUERY` / `_CONV_PERMISSION` are the swap point. Per-conversation visibility is therefore NOT enforced in Desk list views until CA1 swaps them (the pages are placeholders, and the API is not built yet, so nothing is exposed).
4. **Contracts were not self-contained**: 16 helper types and 4 errors were named but undefined; `Conv Inbox.reopen_window_hours` (used in 5.1) was missing from 4.2. Added.
5. **Contracts mention `Doc` and `SendOutcome` only in quotes**; `Doc` is `Any` in the stub.
6. `design.md` 4.1 says Sales Chat Message `text` is kept and mirrored as `body_text`. Both exist; CA1 owns keeping them in step.
7. The Desk `Sales Conversation` form is still a default Frappe form for the new DocTypes until CA2; CA2's acceptance item 11 covers it.
8. Not done here (belongs to later sprints or needs a bench): `rsa_help.js` guide texts for the new pages, the JS limits panel (`sales_channels.js` shows four limits, not the support AI limit), `bn.csv` entries, a migrate run on a real bench. CI will run migrate on the new DocTypes; a first failure there is the Step 0 reviewer's to read.

## 5. Security notes

New DocTypes follow the tenant hooks; no endpoint, page or route is live (routes answer 404, pages show a placeholder). No secrets, no storage, no outbound calls. The Viewer role is read-only. `auto_reply_enabled` is admin-only at the field level. The Chatwoot notice is in place before any ported file.
