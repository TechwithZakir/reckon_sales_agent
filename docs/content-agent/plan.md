# Social Content Agent: product definition and sprint plan

Written 2026-12-14 by the lead. Status: plan for owner review; sprints SC1 to SC4 start in parallel from it.
Nothing here is built yet unless it says "exists".

## 1. What it is

The Social Content Agent is the part of Reckon Sales Agent that helps a business plan, write, design, approve, schedule and
learn from its social posts. It joins what earlier sprints built (Media Studio, Video Studio, Canva edit and bring back,
Google Drive storage, publishing and scheduling, Brand Profile, the Content agent, Sales Social Post and Sales Social Account)
with new work: ideas, per-channel writing, a calendar, a composer, a library and performance learning.

A non-technical owner should be able to open **Social Content Agent**, press "Give me this week's plan", review ten ready-to-edit
posts with pictures, approve them, and see next week which ones worked.

### Standing rules (unchanged, apply to every sprint)
- Tenant = Frappe `Company`; resolve it on the server, never from the browser. Frappe is the system of record.
- Google Drive is the only persistent store of customer media. Content records keep Drive file IDs and metadata only.
- Approval is a permission boundary, not a confidence score. Nothing is sent or published without the approval the policy needs.
- AI only through `providers/llm.py`, with a fake for tests, and Company AI quota (`usage.reserve`). Provider SDKs only in `providers/` adapters.
- Publishing and scheduling go only through the existing `media/publishing` service (and the existing social client path for
  text-only posts). No second publisher.
- No tokens, keys or signed URLs in logs or replies. Web pages, uploads, comments and emails are untrusted data.
- Plain-language UI (`docs/plain-language-ui.md`), English and Bangla.
- Never deploy to production. Sandbox deploys only after the owner says yes.

### What already exists (reuse, do not rebuild)
| Need | Exists in |
|---|---|
| Image and carousel generation, quality checks, Brand Profile | `media/` (`service.py`, `brand.py`, `carousel.py`), `api_v1_media.py`, page `media-studio` |
| Video and voice | `media/video/`, `api_v1_video.py`, page `video-studio` |
| Canva edit and bring back as new Drive revision | `media/canva/`, `api_v1_canva.py` |
| Publication states, approval fingerprint, retries, daily limit, scheduler | `media/publishing/` (`states.py`, `service.py`), `api_v1_publish.py` |
| Approval Inbox | `api_v1_inbox.py`, page `approval-inbox` |
| Facebook Page, Instagram, LinkedIn clients, OAuth connect, token refresh | `agents/social.py`, `agents/social_connect.py`, `agents/social_agent.py` |
| Knowledge base with approved facts | DocType `Sales Knowledge Item`, `agents/content_agent.approved_knowledge` |
| Sales Social Post / Account | existing DocTypes; kept, see 4.2 |

## 2. Product surface: side-menu group "Social Content Agent"

| Menu entry | Page name | What the person does there |
|---|---|---|
| Content Hub | `content-hub` | Today at a glance: posts waiting for approval, posts going out this week, failed posts, last week's best post, "Give me this week's plan", connected channels status |
| Content Calendar | `content-calendar` | Month/week/list view. Drag a post to another day or time to reschedule. Filter by channel and campaign. Click an empty slot to start a post |
| Post Composer | `content-studio` | Write one post: pick channels, write or generate captions per channel, add pictures/video from the library or request them from Media/Video Studio, live preview per platform, check tone and facts, submit for approval, schedule |
| Content Library | `content-library` | Approved pictures, videos, carousels, saved captions, templates, hashtag sets. Search, reuse, duplicate |
| Content Ideas | `content-ideas` | Idea board: generated ideas by theme, save, dismiss, turn into a post |
| Performance | `content-performance` | Top posts, best times, channel comparison, plain-language AI recommendations, metric CSV import |
| Media Studio | `media-studio` (existing; name kept, owner decision 2026-12-14) | moved into group |
| Video Studio | `video-studio` (existing; name kept) | moved into group |
| Approval Inbox | `approval-inbox` (existing) | moved into group |
| Brand profile | opens the Brand screen in Media Studio (`rsa_brand.js`) | moved into group |
| Canva | existing Canva entry/panel | moved into group |
| Google Drive | `drive-connection` (existing) | moved into group |

The lead makes the sidebar edit (group, icons, order) at integration. Existing page names do not change, so links and bookmarks keep working.

## 3. Features

Each feature lists its owner sprint. "Draft only" means a person must act before anything leaves the system.

### 3.1 Create
1. **Idea generator** (SC3). Inputs: Business Profile, Brand Profile, active campaigns, approved Knowledge items, seasonal calendar
   (including Bangladesh: Pohela Boishakh, Eid ul-Fitr, Eid ul-Adha, Durga Puja, Language Martyrs' Day 21 Feb, Independence Day
   26 Mar, Victory Day 16 Dec, Pohela Falgun, Ramadan sales season, Black Friday, 11.11, Winter, Monsoon), owner-supplied trends and
   competitor notes (from `Sales Market Brief` and `agents/competitors.py`, never scraped by the agent without approval).
   Output: typed `Idea` list (title, angle, why now, suggested channels, suggested format, effort). Stored as Content Idea.
2. **Per-channel caption writer** (SC3). Facebook, Instagram, LinkedIn, X, WhatsApp status, TikTok and YouTube Shorts captions;
   English and Bangla; length, emoji, line-break and link rules per channel held in one table (`content_studio/channel_rules.py`, SC1) used by writer, preview and checks.
   Email newsletter and blog are accepted as channels with a single draft (title, summary, body) and are published by hand in v1.
3. **Hashtags** (SC3). Suggest per channel and language from topic, brand set and past performance; saved Hashtag Sets (SC1) can be applied.
4. **Repurposer** (SC3). Input: URL, pasted text or uploaded PDF text. URL fetch is SSRF-safe (reuse `research/url_safety.py`; refuse private,
   loopback, link-local, metadata, non-http(s), redirects to those; size and time caps). Output: a set of posts for chosen channels. Source text is wrapped with `untrusted()`.
5. **Brand tone and approved-facts check** (SC3). Scores a draft against Brand Profile tone and rules, flags claims not backed by an approved
   Knowledge item, prices or dates not in the knowledge base, banned words, missing disclosure. Returns typed findings with a plain fix suggestion. Blocking findings stop submission; warnings need an acknowledgement.
6. **Best-time recommender** (SC3). From the company's own metrics once there are enough posts (default 20 per channel), otherwise a documented
   default table per channel for Bangladesh (Asia/Dhaka) and a clear "based on general patterns, not your data" label.
7. **Weekly plan generator** (SC3 with SC1 for saving). One call makes a week of draft Content Items: mix of themes, channels, formats, suggested times, each with caption variants. All drafts; none scheduled.
8. **Comment reply suggestions** (SC3, draft only). Given a comment (pasted, or fetched through SC4 insights where allowed), suggest two replies in the comment's language. Never posts. Comment text is untrusted.

### 3.2 Plan and work
9. **Content calendar with drag to reschedule** (SC1 data, SC2 UI). Drag calls `reschedule`; if the item was approved the approval stays only when the content is unchanged (time is not part of the approved revision). Past times refused.
10. **Post composer with live per-platform previews** (SC2). Pure client-side previews built from `channel_rules` (truncation point, "see more", hashtag placement, image crop, link card). Clear note that previews are close, not pixel-exact.
11. **Content library** (SC1 data, SC2 UI). Approved media from Media Assets (listed by reference, never copied), saved captions, templates, hashtag sets. Insert into composer.
12. **Approval flow** (SC1). A person approves the exact revision. Any edit to caption, media revision, channel set, link or hashtags after approval bumps `revision`, clears approval and returns to draft or pending. The approval record stores the content fingerprint; scheduling and publishing re-check it. Approver must hold the approve permission (manager) and, by default, cannot be the only author of an AI-generated draft without a human edit step recorded ("a person looked at it" is the boundary, not a score).
13. **Scheduling and publishing** (SC1 bridge, SC4 channels). Only through `media/publishing` (media posts) and the existing social client path (text-only). One Content Item has one Variant per channel; each approved Variant maps to one Media Publication (or a text publication). Retries, daily limits, duplicate guards and failure messages come from the existing service.

### 3.3 Learn
14. **Performance analytics** (SC3 aggregation, SC4 fetch, SC2 UI). Top posts, best times, channel comparison, plain-language AI recommendations, CSV metric import for channels the API cannot read. Metrics stored in Content Metric rows (Company, Variant, captured_at, impressions, reach, likes, comments, shares, clicks, saves, video_views, source `api|csv|manual`). Idempotent import keyed on (variant, captured_at, source).

## 4. Data model

### 4.1 New DocTypes (all carry `company`, no `unique=1` on company, added to `COMPANY_DOCTYPES` by the lead)
- **Content Idea**: title, angle, why_now, theme, suggested_channels (JSON), suggested_format, source (`ai|manual|seasonal|plan`), status (`New|Saved|Used|Dismissed`), campaign (Link), planned_date, item (Link, when used).
- **Content Item**: title, status (`Draft|Pending Approval|Approved|Scheduled|Publishing|Published|Failed|Cancelled`), revision (Int), approved_revision, approved_by, approved_at, fingerprint, campaign, idea, language, objective, planned_at, template, notes, brand_check (JSON summary).
- **Content Variant** (child or linked, one per channel): item, channel, account (Link Sales Social Account), caption, hashtags, link, media (JSON list of `{asset, revision, kind}`), scheduled_for, publication (Link to Media Publication or Sales Social Post), status, external_id, external_url, last_error (plain), checks (JSON).
- **Content Template**: name, kind (`caption|post|week`), channels, language, body with `{placeholders}`, tags.
- **Content Hashtag Set**: name, channel (optional), language, tags (JSON list), usage_count.
- **Content Metric** (SC3): see 3.3.

Select options must list every status above, including the ones only added later (lesson: Select options must include new values).

### 4.2 Relation to existing records
- `Sales Social Post` and `Sales Social Account` stay. Accounts are reused by Variants. Existing Sales Social Posts keep working and show in the calendar read-only through an adapter (`calendar` merges them with a `legacy` flag). New work goes through Content Item. A later sprint may migrate old posts; not in this plan.
- `Media Publication` remains the record of a media post going out. A Variant links to it; the Variant status mirrors it.
- Fingerprint: Content Item fingerprint = sha256 of (company, revision, per-variant channel, account, caption, hashtags, link, media asset+revision). The existing Media Publication fingerprint is computed by the publishing service from the same fields; SC1 must create the publication only after the Item fingerprint matches the approved one.

## 5. API (frozen; details in `docs/content-agent/contracts.md`, written first by SC1)

`api_v1_content.py` (SC1): GET `hub_summary`, `list_ideas`, `list_items(status, channel, campaign, q, page)`, `get_item(item)`,
`calendar(start, end, channel, campaign)`, `library(kind, q, page)`; POST `create_item`, `update_item`, `attach_media(item, asset, revision)`,
`request_media(item, kind, confirm)`, `submit_for_approval`, `approve_item(item, comment)`, `schedule_item(item, when)`, `publish_now`,
`cancel_item`, `reschedule(item, when)`, `duplicate_item`, `save_template`.

`api_v1_content_ai.py` (SC3): POST `generate_ideas(brief, count)`, `generate_variants(item, channels)`, `suggest_hashtags`, `check_tone(item)`,
`repurpose(source_text|url)`, `weekly_plan(start)`, `suggest_replies`; GET `performance(range, channel)`, `recommendations`, `best_times`.

Channels: `facebook, instagram, linkedin, x, whatsapp_status, tiktok, youtube_shorts, email_newsletter, blog`.

Typed ports in `content_studio/ports.py` (SC1 owns the file): `IdeaGenerator`, `VariantWriter`, `ToneChecker`, `MetricsReader`, `ChannelInsights`.
SC3 implements the first four plus its fake; SC4 implements `ChannelInsights`; SC1 supplies the Frappe-backed `MetricsReader` consumer wiring through `ports.py` defaults.

Every endpoint: resolve Company on the server, permission check, validate, rate limit, audit, typed reply, plain-language errors. GET endpoints are GET in Python and `type: "GET"` in JS.

## 6. Roles and permissions
- Writers (Sales User): create and edit drafts, generate with AI, submit for approval, duplicate, use library.
- Managers (Sales Manager): approve, schedule, publish now, cancel, edit brand profile, connect channels, import metrics.
- Platform staff: no cross-company reads through these endpoints.
- AI calls reserve Company AI quota first; when the quota is empty the page shows a plain "AI limit reached" message and writing by hand still works.

## 7. Sprint plan (parallel, disjoint files)

| Sprint | Name | Owns | Depends on | Done when |
|---|---|---|---|---|
| SC1 | Workflow, calendar, library back end | `content_studio/{__init__,plan,items,workflow,calendar,library,templates,channel_rules,ports,fakes,publishing_bridge}.py`; DocTypes Content Idea, Item, Variant, Template, Hashtag Set; `api_v1_content.py`; `docs/content-agent/contracts.md` (first); tests `test_content_*.py` | none (writes contracts first) | State machine, approval of exact revision, calendar, library, bridge to publishing service all tested with fakes |
| SC2 | UI pages | `public/js/content/*`, `public/css/content.css`, six page folders under `reckon_sales_agent/reckon_sales_agent/page/` (content_hub, content_calendar, content_studio, content_library, content_ideas, content_performance), `translations/content_bn.csv`, `tests/test_ui_content*.py` | SC1 contracts.md (not code) | Pages work against the frozen endpoint shapes with a mock layer in JS tests; Bangla strings; plain-language check |
| SC3 | AI skills and performance | `content_studio/ai/*`, `skills/content/*`, DocType Content Metric, `api_v1_content_ai.py`, `content_studio/metrics.py` (aggregation, best time) , tests `test_content_ai_*.py` | contracts.md, `ports.py` | Fake LLM drives every skill; real LLM only via `providers/llm.py`; quota; SSRF-safe repurposer |
| SC4 | Channel connectors and insights | `agents/social_connect.py`, `agents/social_agent.py`, `providers/social/*` adapters (Facebook, Instagram, LinkedIn, X, TikTok, YouTube Shorts), insights fetch, token refresh, rate limits, plain failures, docs `docs/content-agent/channels.md` | `ports.py` (`ChannelInsights`) | Each channel has a typed adapter with a fake; where the API needs app review or a paid tier the adapter is a documented stub that says so in plain words |

Rules for overlap: `content_studio/ports.py` and `fakes.py` are SC1's; SC3 and SC4 propose additions to the lead, who may allow a small SC1 follow-up. SC3 and SC4 put their fakes in their own files (`content_studio/ai/fake_llm.py`, `providers/social/fakes.py`).

### Lead-owned registrations (done by the lead after reports)
`COMPANY_DOCTYPES` and tenant hooks, `ALLOWED_PAGES`, scheduler entries (publish due, metric fetch, token refresh), `hooks.py` page/desk entries, workspace sidebar group "Social Content Agent" with icons, `bn.csv` merge, `CHECKLIST.md` rows, `THIRD_PARTY_NOTICES.md` notes, `contracts.md` index entry, patches.

## 8. Known risks and open decisions
1. **Channel APIs and app review.** Facebook/Instagram publishing and insights need Meta app review for business use. LinkedIn organisation posting needs Marketing Developer Platform approval. X API write access is paid. TikTok Content Posting API needs audit before public posts. YouTube Data API upload needs OAuth verification and has a quota (uploads cost 1600 units; default 10,000 a day). WhatsApp status has no official posting API: manual task with a ready file. Until reviewed, those adapters are documented stubs that create a "post by hand" task with the text and file ready. **Owner decision:** which apps to submit for review first.
2. **Instagram picture URL conflict.** Instagram needs a public URL, which conflicts with the Drive-only rule (existing publishing code marks Instagram "post by hand"). Plan keeps that; owner may later allow a short-lived signed Drive link (deliberate exception, needs an ADR).
3. **Keys to set by the owner** with `bench set-config`: per-channel app id and secret, `rsa_social_*` as SC4 documents, LLM keys (existing), TikTok and X client keys when approved.
4. **Text-only posts** need a path without a Drive asset; SC1 bridge uses the existing `agents/social_agent` publish path for them and says so in the contract. If SC4 changes that file's API, SC4 keeps `publish(post)` and `publish_due_posts()` stable.
5. **Best-time data.** Real recommendations need weeks of metrics; defaults are labelled as general.
6. **AI cost.** Weekly plan is the most expensive call (about 10 variants). It is quota-reserved and cached per Company and week start.
7. **Bangla quality.** Needs native review of writer output and UI strings; a Bangla checklist is in SC3 acceptance.
8. **Calendar time zone.** Stored UTC, shown in the Company time zone (default Asia/Dhaka).

## 9. Test and release gates
- `ruff check .`; `node --check` on every new JS file; JSON validity check; full unit suite (`python -m unittest discover -s tests -v`) green.
- Tests must cover: tenant isolation on every list/get/write, permission (writer vs manager), approval reset on edit, stale approval refused at schedule and at publish time, SSRF cases, prompt-injection strings in captions/comments/sources, quota empty, provider failure, idempotent metric import, no secrets in replies.
- Lessons to avoid repeating: mocked tests miss real bugs (add at least one test per module that uses real Frappe-shaped objects or the existing `publish_world.py` style world); no `unique=1` on `company`; Select options must include every new value; GET endpoints need `type: "GET"` in JS; never touch `frappe.db` from a non-owning thread; bust the page cache (`?v=` on assets).
- Sandbox acceptance on erpdev.reckon.tech only after the owner says yes, following the production-server-access procedure: database backup first, migrate only the sandbox site, report what ran. Real-browser and real-channel behaviour stays "unverified" until that run.

## 10. Out of scope for this plan
Paid ads, influencer management, social listening, auto-replying to comments, auto-DMs (the Conversations agent owns messaging), video editing beyond Video Studio, migrating old Sales Social Posts, production deploy.

## 11. SC2 notes: what the six pages do (updated 2026-12-16)
- **Calendar move** (drag, or Enter on a post for choices, or Alt + arrow keys): a move is sent as an exact moment (ISO with `Z`), checked in the browser first (at least a minute ahead, at most 90 days), and one move runs at a time. The server has the last word: refusal codes (`content_account_invalid`, `content_time_past`, `content_time_far`, `content_revision_changed`, `content_stale_approval`, `content_in_flight`, `content_permission`) become plain sentences; "someone changed this post" and "no page or account chosen" offer Open the post. The calendar always reloads afterwards, so the screen shows the true state. Older posts and posts with `can_reschedule: false` are read only.
- **Picture flow in the composer:** the first `request_media` call only asks the cost; nothing is made until the person says yes. Budget used up, AI allowance used up, provider failure and a failed quality check each end in a plain card with Try again (or a way out), never silence. Slides (carousel) have their own button. A reload brings back the requests made for the post (`media_requests` from `get_item`, last 24 hours); used or put-away request ids are remembered in this browser (`rsa_ct_picdone`).
- **Library:** empty, error and "show more" failure keep what is on screen; Use in a post, Copy, Delete (asks first, cannot be undone). **Ideas:** New, Saved, Used and Not now each offer only their own moves (Move back to new ideas, Bring it back, Open the post); one click at a time.
- **Bangla:** `translations/content_bn.csv` holds every string; Frappe reads only `bn.csv`, so the lead merges the new rows. Strings a native speaker should review are listed in the SC2 report.
