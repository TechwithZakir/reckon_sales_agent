# S5 conformance: UI, internal API layer, webhooks, legal pages

Checked 2026-12-13 against `docs/Extended_SalesAgent.docx`. Nothing here was run on a bench or in a real browser; "done" means
code plus unit tests. Status: done / partial / missing.

| Design section | Requirement | Status | Evidence | What S5 did / what is left |
|---|---|---|---|---|
| 2.4 UI | Media Studio: brief, platform presets, cost check, campaign link, jobs list | done | `page/media_studio/media_studio.js`, `tests/test_ui_pages.py` | Presets, cost check with budget stop, server job list (`list_jobs`), localStorage fallback. Campaign choice is a Link field to Sales Campaign (no new endpoint) |
| 2.4 UI | Approval Inbox | done | `page/approval_inbox/`, `api_v1_inbox.py`, `tests/test_ui_api.py` | New page, managers only. Pictures, videos, Canva returns, agent runs, posts. Run/post decisions read the fingerprint on the server |
| 2.4 UI | Brand Profile screen | done | `public/js/rsa_brand.js`, `api_v1_media.get_brand_profile/save_brand_profile` | Colours, tone, rules, logo (from an approved picture only), position/size, budget, allowed services. Manager-only save |
| 2.4 UI | Drive page: choose root folder, status, reconnect, revoke | partial | `page/drive_connection`, `rsa_picker.js`, `api_v1_drive.get_picker_config` | Picker only shows when site config has the picker key and app id. Picker flow not tested in a real browser |
| 3.3 | Brand rules shown/edited per Company | done | as Brand screen | Server resolves Company |
| 7.1 | References from approved assets | done | media_studio.js | Reference choice limited to approved assets |
| 7.1 | Uploaded product photographs as references | missing | none | No upload endpoint: customer media may only live in Drive. Needs a Drive-upload API from the storage stream |
| 7.1 | Variations and carousel (2 to 10 slides, preview first) | done | `preview_carousel`, `create_carousel`, `create_variation` | Uses S2 service |
| 8.2 | Video: durations 10/15/20/30, voice/language, overlays, logo | done | `video_studio.js`, `api_v1_video.video_options/create_storyboard(options)` | Other sizes via `make_platform_version` |
| 8.2 | Voice Studio as its own screen | partial | voice choice inside Video Studio | No standalone screen |
| 14 | API groups under `api_v1_*` with versioning | done | `api_v1_inbox.py`, `api_v1_webhooks.py` plus existing | New modules follow the same seams, rate limits, plain-language errors |
| 14.1 | Nine-step example endpoint (auth, Company, permission, validate, budget, idempotency, enqueue, audit, typed reply) | partial | `api_v1_media/video/inbox` | Steps are followed per endpoint by existing helpers; publishing and agent calls depend on S1/S4 modules whose names I assumed |
| 14.2 | Webhooks: signature, timestamp, replay, size cap, idempotent, async | done | `webhooks/verify.py`, `api_v1_webhooks.py`, `tests/test_webhooks_*.py` | Redis-backed event store (7 days). Providers are synchronous today, so no real callbacks yet. Durable store is an open question |
| 15.1 | Plain-language UI, help text | partial | `tests/test_ui_pages.py` jargon check | Jargon and all-caps checks added; per-page help component (`rsa_help.js`) not re-audited |
| 15.5 | Bangla for every label | done | `translations/bn.csv` (+165 rows), `test_ui_pages`, `test_translations` | Needs native-speaker review |
| 15.5 | GET calls use GET, no stale page cache | done | `test_ui_pages` matcher of JS calls vs whitelist; `?v=` on `frappe.require` | |
| 18 Phase 3 | Media UI | done | above | |
| 18 Phase 5 | Publishing UI with schedule picker | partial | `rsa_publish.js`, `api_v1_inbox.publish_asset/decide_publication` | `api_v1_publish.py` does not exist yet; I call S4's service through name tables. Needs confirmation of names and argument shapes |
| Legal | Privacy policy, terms, Google verification guide | done | `www/privacy-policy.html`, `www/terms-of-service.html`, `docs/google-app-verification.md`, `tests/test_ui_legal.py` | Owner legal review required |
| Sidebar | Media/Video/Drive entries missing after migrate | done (diagnosis) | see report | Root cause: only the one-time patch writes the live `Sidebar`; `install.py` writes the inert `Workspace Sidebar`. Fix is in lead-owned `install.py` |

## Owner requirement: purpose-built screens, not Desk forms

Every screen a business user touches is a purpose-built page. Shared set: `public/js/rsa_ui.js` and `public/css/rsa_ui.css`
(badges, empty states, step list, plain money, confirm dialog, heading focus), plus the older `rsa_media.js/css` that the
media pages already use. Rules checked in `tests/test_ui_pages.py`: shared set loaded, cache-busting `?v=`, heading focus,
plain-language and Bangla checks, GET reads / POST writes matched against the whitelist, no Company sent from the browser.

| Screen | Page | Status | Notes |
|---|---|---|---|
| Media Studio (make, jobs, pictures, posts, brand, approve) | `media-studio` | done | Videos shown as video tiles; guides list pictures only; Versions control (older versions open and download) |
| Video Studio | `video-studio` | done | |
| Drive connection | `drive-connection` | done | Folder chooser needs site config; unverified in a real browser |
| Canva | inside Media Studio | done | Designs show file name and plain state (Open / Brought back as version N) |
| Approval Inbox | `approval-inbox` | done | New |
| Brand Profile | tab in Media Studio | done | Colour pickers, tone quick choices, logo from approved pictures (stored in Drive), budget in USD. Not a separate page route |
| Publishing and scheduling | dialog and Posts tab | done | Manager asked to confirm via the dialog; schedule picker |
| Agent run status | `agent-runs` | done | New. Timeline of plain steps, Stop and Try again each ask first. Uses `api_v1_agents` |
| Cost and usage overview | `usage-overview` | done | New. `get_usage_overview` (managers only); plain money, no service names |

Design rules covered: one primary action per screen, empty states that explain the next step, colour badges with words,
confirmations before stopping or posting, keyboard focus styles, mobile width (`max-width: 600px` rules), Bangla labels.
Not done: a step-by-step wizard with a progress bar for Media Studio (it is a single form with a cost check first).

### Pages that still fall back to Desk forms or lists
Lead-owned `workspace_sidebar/sales_agent.json` still sends business users to: Sales Agent Settings, Messages sent
(Sales Outreach Message), Do-not-contact list (Sales Suppression Entry), all the "Advanced" group DocType lists, Social
posts and Social accounts, Usage and limits (Sales Usage Ledger: now replaced by the Costs and Usage page), Business
profile, Lead source settings. Those are other streams' areas; each needs its own guided page. The sidebar should also
gain entries for Approval Inbox, Agent Runs and Costs and Usage and hide the raw DocType lists from business roles.

### Checked against the real S1 and S4 APIs (14 Dec)
`api_v1_inbox` was written against assumed names. Now matched to `api_v1_agents` (`list_executions` returns
`{items}`, `retry_execution`) and `api_v1_publish` (keyword arguments, string schedule time). The test fakes use the
same signatures.
