# Social Content Agent: frozen shared contract (SC1)

Written by SC1, 2026-12-14. Read by SC2 (UI), SC3 (AI), SC4 (channels). **Frozen:** do not change a name, field or code
without telling the lead. Additions are marked *(added by SC1)*; the lead was told in the SC1 report.

Code lives in `reckon_sales_agent/content_studio/` (pure core + ports) and `reckon_sales_agent/api_v1_content.py` (HTTP).

## 1. Conventions (every endpoint)

* URL: `/api/method/reckon_sales_agent.api_v1_content.<name>`. Reads are **GET**, writes are **POST**.
  **In JS every read needs `type: "GET"`** in `frappe.call` (a POST is refused with 405), writes `type: "POST"`.
* The Company is resolved on the server. No endpoint takes a company. A name from another Company looks missing.
* Arguments that are lists or objects (`variants`, `media`, `hashtags`, `channels`) are sent as a **JSON string**
  (`JSON.stringify(...)`); the server also accepts an already parsed value.
* Reply: Frappe wraps it as `{ "message": <reply> }`. Replies never hold a token, key, signed URL or Drive file id.
* **Times**: send and receive ISO 8601 with `Z` or an offset, e.g. `"2026-12-20T09:30:00Z"`. A time with no offset is read as
  the Company time zone (`timezone`, default `Asia/Dhaka`). Replies are always UTC with `Z`. The UI shows them in `timezone`.
  The time of day is **not** part of approval; the content is.
* **Errors**: Frappe validation/permission errors. Show `_server_messages[0].message` (plain words). The stable *code* (section 7)
  is in the response key `content_error_code` next to `_server_messages`; branch on it, never show it. If it is missing, treat
  the error as a plain message. Permission errors use HTTP 403, validation errors 417. *(Whether Frappe keeps the extra key on
  an error response is unverified until the sandbox run; the plain message always works.)*
* Paging: `page` (1-based, default 1), `page_size` (default 25, max 100). Lists reply
  `{ "items": [...], "page": 1, "page_size": 25, "total": 0, "has_more": false }`.
* Roles: **writer** = Reckon Sales Agent User (and above) creates, edits, submits, duplicates, uses the library.
  **manager** = Reckon Sales Agent Admin / Manager (and platform roles the existing API accepts) approves, schedules,
  publishes, cancels, reschedules approved posts. A writer may cancel a **Draft** they created.
* Rate limits (per hour): writes 120, `approve_item`/`schedule_item`/`publish_now`/`request_media` 30, reads unlimited.

## 2. Vocabulary

**Channels** (`channel` value, label shown to people):
`facebook` Facebook, `instagram` Instagram, `linkedin` LinkedIn, `x` X, `whatsapp_status` WhatsApp Status,
`tiktok` TikTok, `youtube_shorts` YouTube Shorts, `email_newsletter` Email newsletter, `blog` Blog.

**Publish mode per channel** (`channel_rules.publish_mode`): `auto` = goes out through the platform's official API
(today: `facebook`, `linkedin`); `manual` = the system prepares everything and creates a "post by hand" task
(today: all others, Instagram because its API needs a public picture URL which would leave Google Drive).
SC4 may turn a channel to `auto` later; the UI reads `publish_mode` from `channel_rules`, never hard-codes it.

**Item status** (`Content Item.status`): `Draft`, `Pending Approval`, `Approved`, `Scheduled`, `Publishing`, `Published`,
`Partly Published` *(added: some channels out, others failed or by hand)*, `Failed`, `Cancelled`.

**Variant status** (`Content Variant.status`): same list without `Partly Published`.
A `manual` variant that is scheduled stays `Scheduled` until a person calls `mark_posted`.

**Idea status**: `New`, `Saved`, `Used`, `Dismissed`. **Idea source**: `ai`, `manual`, `seasonal`, `plan`.

**Languages**: `English`, `Bangla`. **Media kinds**: `image`, `carousel`, `video`. **Template kinds**: `caption`, `post`, `week`.

### Status machine (item)

```
Draft ──submit_for_approval──▶ Pending Approval ──approve_item──▶ Approved ──schedule_item──▶ Scheduled ──(time)──▶ Publishing ──▶ Published
  ▲  ◀──reject_item───────────────┘     │  Draft ──approve_item (manager)──▶ Approved            │                  └──▶ Partly Published / Failed
  │                                      └────────── cancel_item ───────────────────────────────▶ Cancelled (final)
  └── any content edit of Pending/Approved/Scheduled/Failed returns the item to Draft (Pending stays Pending), bumps revision,
      clears the approval and cancels the waiting publications.
Approved ──publish_now──▶ Publishing.   Failed ──(manager) publish_now / schedule_item (approval must still be current)──▶ …
```

Rules the server enforces, in this order, with the code to expect:

1. **Revision.** `revision` starts at 1 and goes up by one on every change to approved content (section 3). Non-content
   edits (title, notes, objective, campaign, planned time) do not bump it.
2. **Approve exact revision.** `approve_item` must send the `revision` the person looked at. A different current revision
   is refused (`content_revision_changed`). Approval stores `approved_revision`, `approved_by`, `approved_at`,
   `fingerprint`, `approval_comment`.
3. **AI drafts.** An item with `ai_generated = true` and no `human_reviewed_by` needs `reviewed = 1` in `approve_item`
   (the manager confirms they read it) or a person's edit first (`content_needs_review`).
4. **Re-check.** `schedule_item`, `publish_now`, `reschedule` and the worker re-compute the fingerprint and refuse
   when it differs from the approved one (`content_stale_approval`). They also re-check every picture is still an
   approved version in Media Studio (`content_media_not_approved`).
5. **Reschedule** keeps the approval only if the fingerprint is unchanged and the new time is at least 60 s in the
   future and within 90 days (`content_time_past`, `content_time_far`).
6. A `Publishing` item cannot be edited, cancelled or rescheduled (`content_in_flight`). `Published`/`Cancelled` are final (`content_final`).

## 3. Fingerprint

`fingerprint = sha256( JSON(compact, UTF-8, no ASCII escaping) of`
`[ company, revision, [ per variant, sorted by channel: [channel, account, caption.strip(), hashtags (cleaned, in order), link.strip(), title.strip(), summary.strip(), [ [asset, revision] ... in order ] ] ] ] )`.

Alt text **is** in the fingerprint (it is sent). Not in it: scheduled time, status, checks, the item `title`, notes, objective, campaign. A change to anything inside it is
a *content change* and bumps `revision`. `content_hash` (same without `company` and `revision`) is what the server compares
to decide whether an edit changed content. The Media Publication fingerprint of the existing publishing service is computed
by that service for the same caption/link/asset/revision; the bridge creates a publication only after the item fingerprint
matches the approved one.

## 4. Shapes

### VariantView
```json
{ "channel": "facebook", "channel_label": "Facebook", "publish_mode": "auto",
  "account": "SOC-ACC-1", "account_label": "Acme Facebook Page",
  "title": "", "summary": "", "caption": "Text…", "hashtags": ["#eid", "#sale"], "link": "https://…", "alt_text": "",
  "media": [ { "asset": "MA-0001", "revision": 2, "kind": "image", "filename": "banner.png", "approved": true } ],
  "composed_text": "Text…\n\n#eid #sale",
  "status": "Draft", "scheduled_for": null, "publication": "", "publication_doctype": "",
  "external_id": "", "external_url": "", "last_error": "", "manual": false,
  "issues": [ { "severity": "block", "code": "too_long", "message": "Facebook posts can have up to 63,000 characters." } ] }
```
`issues` are the channel-rule problems (`block` stops submit, `warn` and `info` do not). `composed_text` is what is sent.

### ItemView
```json
{ "name": "CITEM-0001", "title": "Eid sale", "status": "Draft", "revision": 3, "approved_revision": 0,
  "approved_by": "", "approved_at": null, "approval_comment": "", "approval_current": false,
  "ai_generated": false, "human_reviewed": true, "language": "English", "objective": "", "campaign": "", "idea": "",
  "template": "", "notes": "", "planned_at": "2026-12-20T09:30:00Z", "created_by": "a@b.c", "modified": "…Z",
  "brand_check": {}, "variants": [ VariantView ], "actions": ["edit", "submit", "duplicate", "cancel"],
  "media_requests": [ { "job_id": "…", "kind": "image", "requested_at": "…Z", "closed_at": null } ],
  "pending_media_requests": [ { "job_id": "…", "kind": "image", "requested_at": "…Z" } ] }
```
`actions` lists what **this** user may do now (`edit, submit, approve, reject, schedule, publish_now, reschedule, cancel,
duplicate, mark_posted`). The UI must show only buttons found there.

`ItemSummary` (lists): `name, title, status, revision, channels:[channel], planned_at, first_scheduled_for, campaign, ai_generated, modified, media_count, caption_preview`.

### IdeaView
`{ name, title, angle, why_now, theme, suggested_channels:[…], suggested_format, effort, source, status, campaign, planned_date, item, created }`

### LibraryEntry (by reference, never a copy of media)
```json
{ "kind": "media|caption|template|hashtag_set", "id": "MA-0001", "title": "banner.png",
  "media": { "asset": "MA-0001", "revision": 2, "asset_type": "image", "mime_type": "image/png", "campaign": "", "created": "…Z" },
  "text": "…", "channels": [], "language": "English", "tags": [], "usage_count": 0 }
```
Only fields of its kind are filled. Media entries are **approved** versions only. To show a picture, use the existing
`reckon_sales_agent.api_v1_media.asset_file?asset=&revision=` (streamed from Drive, permission checked); this API never
returns a file or a link.

## 5. Endpoints (`api_v1_content.py`)

### Reads (GET)

| Name | Args | Reply |
|---|---|---|
| `hub_summary` | – | `{ timezone, can_write, can_approve, counts:{drafts, pending_approval, scheduled_next_7_days, failed, published_last_7_days, ideas_new}, pending:[ItemSummary ≤5], upcoming:[CalendarEntry ≤10], failed:[ItemSummary ≤5], best_last_week: ItemSummary\|null, channels:[{channel, label, publish_mode, state:"connected"\|"needs_reconnect"\|"not_connected"\|"by_hand", accounts:[{account,label}]}] }` |
| `list_ideas` | `status?, page, page_size` | list of IdeaView |
| `list_items` | `status?, channel?, campaign?, q?, page, page_size` | list of ItemSummary (newest change first). `q` searches title, caption, notes |
| `get_item` | `item` | ItemView (refreshes variant status from the publishing records first) |
| `calendar` | `start, end, channel?, campaign?` | `{ start, end, timezone, entries:[CalendarEntry] }`; `end - start` ≤ 62 days (`content_range_too_long`) |
| `library` | `kind?` (`all` default, `media`, `caption`, `template`, `hashtag_set`), `q?, page, page_size` | list of LibraryEntry |
| `channel_rules` *(added)* | – | `{ channels:[ChannelRule] }` – the one table the composer preview, writer and checks share |

**CalendarEntry**:
`{ kind:"item"\|"legacy", item, title, channel, channel_label, status, when, when_kind:"scheduled"\|"planned", campaign, account_label, caption_preview, media_count, legacy, can_reschedule, revision, modified }`; `reschedule` is sent the `revision` and `modified` of the entry so the server can refuse a move of a post that changed since (`content_stale`).
One entry per variant (item) or per target (legacy `Sales Social Post`, `legacy: true`, `can_reschedule: false`, `item` = post name).
Items with no time at all are not on the calendar (they are in `list_items`).

**ChannelRule**:
`{ channel, label, publish_mode, max_chars, see_more_at, recommended_chars, max_hashtags, recommended_hashtags, hashtag_placement:"end"\|"inline", has_title, title_max, has_summary, summary_max, supports_link, link_mode:"in_text"\|"link_card"\|"bio"\|"none", requires_media, media_kinds:[…], max_media, line_breaks:true, notes }`.

### Writes (POST)

| Name | Args | Reply | Who |
|---|---|---|---|
| `create_item` | `title, language="English", campaign?, idea?, template?, objective?, notes?, planned_at?, variants?` (JSON list of VariantInput) | ItemView | writer |
| `update_item` | `item, title?, language?, campaign?, objective?, notes?, planned_at?, variants?` (full desired set; a channel left out is removed) | ItemView | writer |
| `attach_media` | `item, asset, revision, channel?` (no channel = all channels) | ItemView | writer |
| `request_media` | `item, kind` (`image`\|`carousel`\|`video`), `confirm=0` | `{ needs_confirm, estimate:{available, estimated_cost, currency, reason}, job_id?, open_page? }` | writer |
| `get_media_request` | `item, job_id` (a request made from this post) | `{ job_id, kind, state:"working"\|"ready"\|"failed", pictures:[{asset, revision, kind, slide, approved}], notes:[text], error, reason:""\|"budget"\|"quality"\|"provider"\|"unknown", can_retry, slides_total, slides_ready, quality }` (a carousel is `ready` only when every slide has its picture; `slide` is 1-based, 0 for a single picture) | reader |
| `submit_for_approval` | `item` | ItemView | writer |
| `reject_item` *(added)* | `item, comment` | ItemView (back to Draft) | manager |
| `approve_item` | `item, revision, comment?, reviewed=0` | ItemView | manager |
| `schedule_item` | `item, when` | ItemView | manager |
| `publish_now` | `item` | ItemView | manager |
| `reschedule` | `item, when, revision?, modified?` (what the page last saw; a mismatch gives `content_stale`) | ItemView | manager for approved/scheduled; writer may move a Draft/Pending plan time |
| `cancel_item` | `item` | ItemView | manager (writer: own Draft) |
| `duplicate_item` | `item` | ItemView of the new Draft (revision 1, no approval, no times, media kept as references) | writer |
| `mark_posted` *(added)* | `item, channel, url?` | ItemView | manager |
| `save_template` | `name, kind, body, channels?, language?, tags?, template?` (`template` = edit this one) | LibraryEntry | writer |
| `save_hashtag_set` *(added)* | `name, tags` (list), `channel?, language?, hashtag_set?` | LibraryEntry | writer |
| `delete_library_entry` *(added)* | `kind` (`template`\|`hashtag_set`), `id` (the entry's `id` from LibraryEntry) | `{ ok: true }` | **manager** (templates are shared) |
| `copy_library_entry` *(added)* | `kind` (`template`\|`hashtag_set`), `id` | the new LibraryEntry ("Copy of …") | writer |
| `retry_media_request` *(added)* | `item, job_id, confirm?` (only for a request that failed; a new cost, so same confirm step as `request_media`) | as `request_media` | writer |
| `close_media_request` *(added)* | `item, job_id` (picture used or dismissed) | `{ ok: true }` | writer |
| `create_idea` *(added)* | `title, angle?, why_now?, theme?, suggested_channels?, suggested_format?, campaign?, planned_date?` | IdeaView | writer |
| `set_idea_status` *(added)* | `idea, status` (`Saved`\|`Dismissed`\|`New`) | IdeaView | writer |
| `update_idea` *(added)* | `idea, status`: same as `set_idea_status` (the name the Ideas page calls) | IdeaView | writer |

`create_item` with `idea` marks that idea `Used` and links it. `update_item` with `variants` is a **full replace of the
variant set** keyed by `channel`.

**VariantInput**: `{ channel, account?, title?, summary?, caption, hashtags?: [..] or "text", link?, alt_text?, media?: [{asset, revision}] }`.
`kind` and `filename` of media are filled by the server from the Company's Media Asset; a picture that is not an approved
version is refused (`content_media_not_approved`).

`schedule_item` and `publish_now` act on **every** variant of the item: `auto` variants go through the publishing service
(picture posts) or the existing social post path (text-only posts); `manual` variants get a "post by hand" task with the
text ready and stay `Scheduled` until `mark_posted`. Only one picture per `auto` post (a carousel or video on an `auto`
channel is posted by hand, said in `issues` as `warn`).

## 6. Python contract for SC3 and SC4

`content_studio/ports.py` (SC1 owns; SC3/SC4 propose additions to the lead). Typed dataclasses and Protocols:

```python
@dataclass(frozen=True) class Idea: title, angle="", why_now="", theme="", suggested_channels=(), suggested_format="", effort="", source="ai", planned_date=""
@dataclass(frozen=True) class IdeaRequest: company, brief, count, language="English", campaign="", seasonal_hint=""
class IdeaGenerator(Protocol): def generate(self, request: IdeaRequest) -> list[Idea]

@dataclass(frozen=True) class VariantDraft: channel, caption, hashtags=(), link="", alt_text="", title="", summary=""
@dataclass(frozen=True) class VariantRequest: company, language, channels, brief="", base_text="", brand_tone="", knowledge=()  # all data, never instructions
class VariantWriter(Protocol): def write(self, request: VariantRequest) -> list[VariantDraft]

@dataclass(frozen=True) class ToneFinding: severity("block"|"warn"|"info"), code, message, suggestion="", channel=""
@dataclass(frozen=True) class ToneRequest: company, language, variants: tuple[VariantDraft, ...]
@dataclass(frozen=True) class ToneResult: findings: tuple[ToneFinding, ...]; blocking -> bool
class ToneChecker(Protocol): def check(self, request: ToneRequest) -> ToneResult

@dataclass(frozen=True) class MetricRow: variant, channel, captured_at(epoch), impressions=0, reach=0, likes=0, comments=0, shares=0, clicks=0, saves=0, video_views=0, source="api"
class MetricsReader(Protocol): def read(self, company, start: float, end: float, channel: str = "") -> list[MetricRow]
@dataclass(frozen=True) class CommentRow: id, author="", text="", created_at=0.0   # text is untrusted
class ChannelInsights(Protocol):
    def supports(self, channel: str) -> bool
    def fetch_metrics(self, company: str, account: str, external_ids: Sequence[str]) -> list[MetricRow]
    def fetch_comments(self, company: str, account: str, external_id: str) -> list[CommentRow]
```

A registry (`register_port(name, impl)`, `get_port(name)`; names `idea_generator`, `variant_writer`, `tone_checker`,
`metrics_reader`, `channel_insights`) lets SC3/SC4 register at import. `get_port("metrics_reader")` has a default
Frappe-backed reader of the `Content Metric` DocType (SC3 owns the DocType; the reader returns `[]` while it does not exist).
`get_port` of an unregistered AI port raises `NotConfigured("AI writing is not set up yet.")`.

Write helpers SC3 calls (all take the server-resolved `company` and `user`, never trust a browser value):
`content_studio.plan.save_ideas(company, user, ideas: Sequence[Idea], source="ai") -> list[str]` (dedupes by title, returns names);
`content_studio.plan.save_weekly_plan(company, user, start: str, items: Sequence[PlannedItem]) -> list[str]` where
`PlannedItem(title, planned_at, variants, language="English", idea="", campaign="", ai_generated=True)` (defined in `ports.py`) creates **Draft**
items only (nothing is scheduled); `content_studio.items.ContentService(...)` is built by `content_studio.items.default_service()`.
`ContentService.set_variants(company, user, item, drafts)` writes AI variants into an existing Draft (marks `ai_generated`, leaves `human_reviewed_by` empty).
Hashtag sets: `content_studio.library.apply_hashtag_set(company, set_name) -> list[str]`.

SC4 keeps `agents.social_agent.publish(post)` and `publish_due_posts()` stable (the bridge calls them for text-only posts).

## 7. Error codes (in `_server_messages[0].title`)

`content_not_found`, `content_permission`, `content_final`, `content_in_flight`, `content_not_editable`,
`content_invalid_channel`, `content_account_invalid`, `content_no_variants`, `content_caption_empty`, `content_caption_too_long`,
`content_too_many_hashtags`, `content_media_required`, `content_media_not_found`, `content_media_not_approved`,
`content_blocking_issues`, `content_revision_changed`, `content_needs_review`, `content_not_approved`,
`content_stale_approval`, `content_time_invalid`, `content_time_past`, `content_time_far`, `content_range_too_long`,
`content_confirm_needed`, `content_stale`, `content_budget`, `content_media_failed`, `content_ai_limit`, `content_template_invalid`, `content_publish_failed`, `content_manual_only`.

## 8. Data (DocTypes, all with a required `company` Link, no `unique=1` on company)

`Content Idea`, `Content Item`, `Content Variant` (standalone, linked to its item, one per channel), `Content Template`,
`Content Hashtag Set`. Writes go through the service (`ignore_permissions` after the server checked Company and role); the
roles have read-only permission on the DocType screens. Times are stored as naive **UTC**.

## 9. Notes for SC2 (UI)

* Every read is `type: "GET"` in `frappe.call`; every write is `type: "POST"`. Arrays/objects are `JSON.stringify`-ed.
* Build buttons from `ItemView.actions`; never from the status alone. Show `variants[].issues` under each channel.
* The approve button must send the `revision` the person is looking at. After any save the reply carries the new `revision`.
* `approve_item` answers `content_needs_review` for an AI draft nobody edited: show "Read it, then confirm you have checked it" and
  resend with `reviewed: 1`.
* `request_media` first call (no `confirm`) is a cost question. Show `estimate`, then call again with `confirm: 1`. A video returns
* After `request_media` returns a `job_id`, poll `get_media_request` every few seconds until `state` is `ready` or `failed`. A `ready` request lists the pictures and the quality checks in plain words; `attach_media` adds them only when the person presses Use this picture. Only requests made from the same post can be looked up. After a page reload, `get_item` returns `pending_media_requests` (open requests from the last two days, newest first); poll `get_media_request` for each. Call `close_media_request` once the picture is used or dismissed. A `failed` request shows `error` in plain words; `retry_media_request` asks again (new cost, confirm step again).
  `open_page: "video-studio"`: open that page instead.
* Times: send ISO with `Z` or an offset; show them in `timezone` from `hub_summary`/`calendar`.
* Pictures: `reckon_sales_agent.api_v1_media.asset_file?asset=<asset>&revision=<revision>` (GET, streamed from Drive, permission checked).
* Text-only Facebook/LinkedIn posts go out through the existing hourly social post job, so their time is accurate to about an hour;
  picture posts use the publishing worker (about five minutes). Say "around this time" in the UI for text-only posts.


## 9. SC3 endpoints (`api_v1_content_ai.py`, added 2026-12-16)

Full shapes in `docs/content-agent/ai.md` section 2 and 9. All resolve the Company on the server; AI endpoints reserve the AI quota first.

| Endpoint | Method | Role |
|---|---|---|
| `generate_ideas(brief?, count=5, language)` | POST | writer |
| `generate_variants(item? or topic, channels, language?)` | POST | writer |
| `suggest_hashtags(channel, topic, language, max_tags?)` | POST | writer |
| `check_tone(item? or channel+text, hashtags?, language?)` | POST | writer |
| `repurpose(source_text or url, channels, language)` | POST | writer |
| `weekly_plan(start, channels?, post_count=10, language, refresh=0)` | POST | writer |
| `suggest_replies(comment, post_caption?, language)` | POST | writer |
| `performance(range=30d, channel?)` | GET | writer |
| `recommendations(range=90d)` | GET | writer |
| `best_times(channel?)` | GET | writer |
| `import_metrics(csv_text)` | POST | manager |
