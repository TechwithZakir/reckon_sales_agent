# Social Content Agent: AI skills and performance (SC3)

Written 2026-12-14 by SC3. Read with `plan.md` and `contracts.md`. Code: `reckon_sales_agent/content_studio/ai/`,
`content_studio/metrics.py`, `api_v1_content_ai.py`, DocType Content Metric, skills in `skills/content/`.

## 1. What is built

| Piece | File | Notes |
|---|---|---|
| Typed results | `ai/types.py` | `Idea`, `VariantDraft` (with typed `Finding`s), `ToneReport`, `HashtagSuggestion`, `ReplySuggestion`, `PlannedPost`, `WeeklyPlan`, `Context` |
| The service | `ai/service.py` | `ContentAI`: ideas, per-channel captions, hashtags, repurpose, tone and facts check, replies, weekly plan |
| Rules (no AI) | `ai/rules.py` | prices, dates, claims against approved facts; banned claims and phrases; competitor names; channel limits; placeholders; key-like text |
| Page reading | `ai/source.py` | repurposer URL fetch through `research/url_safety.fetch` with tighter caps |
| Company context, quota | `ai/context.py` | Brand Profile, Business Profile, approved Knowledge, campaigns, hashtag sets; `FrappeMeter` (usage.reserve); `build_ai` |
| Ports | `ai/ports_impl.py` | `AiIdeaGenerator`, `AiVariantWriter`, `AiToneChecker`, `ContentMetricsReader`; `register()` |
| Fake model | `ai/fake_llm.py` | `ContentFakeLLM`, deterministic, English and Bangla |
| Seasons | `ai/seasons.py` | Bangladesh dates for ideas and the weekly plan (lunar dates marked approximate) |
| Metrics | `metrics.py` | aggregation, top posts, channel comparison, best times, recommendations, strict CSV import, `FrappeMetricStore` |
| DocType | `content_metric/` | Company-scoped; named by a hash of (Company, variant, captured_at, source) so import is idempotent |
| Skills | `skills/content/*` | idea-generator, caption-writer, hashtag-suggester, content-repurposer, tone-checker, weekly-planner, reply-suggester |

## 2. API (`api_v1_content_ai.py`)

No endpoint takes a Company. All need a Sales Agent role (`import_metrics` needs manager). POST endpoints are rate limited.
Errors are plain sentences (`frappe.throw`). GET endpoints are `type: "GET"` in JS.

| Endpoint | Arguments | Returns |
|---|---|---|
| POST `generate_ideas` | `brief?, count=5 (max 12), language="English"` | `{ideas: [{title, angle, why_now, theme, suggested_channels, suggested_format, effort}]}` |
| POST `generate_variants` | `item?` (Content Item name) or `topic`, `channels` (list/JSON/comma text), `language?` | `{variants: [VariantDraft]}`. Drafts only; SC2 passes them to SC1 `update_item` |
| POST `suggest_hashtags` | `channel, topic, language, max_tags?` | `{channel, language, tags: ["#a"]}` |
| POST `check_tone` | `item` (all its channel versions) or `channel, text, hashtags?` | `{reports: [{channel, findings: [{severity, code, message, fix, excerpt}], tone_ok, note}], can_submit}` |
| POST `repurpose` | `source_text` or `url` (not both), `channels, language` | `{variants: [VariantDraft], source_title}` |
| POST `weekly_plan` | `start` (any date in the week), `channels?, post_count=10 (max 14), language, refresh=0` | `{start (Monday), posts: [PlannedPost], note, cached}` |
| POST `suggest_replies` | `comment, post_caption?, language` | `{replies: [{text, tone}], note}`. Draft only |
| GET `performance` | `range` (`7d 30d 90d 365d all`), `channel?` | `{range, summary, top_posts, posts, channels, weekly, freshness, notes, has_data}` (section 4a) |
| GET `recommendations` | `range=90d` | `{recommendations: [{kind, basis, text, ...}]}` (rule based, costs no AI) |
| GET `best_times` | `channel?` | `{timezone: "Asia/Dhaka", channels: [{channel, basis: own|general, label, posts, posts_needed?, slots: [{weekday, day, time}]}]}` |
| POST `import_metrics` (manager) | `csv_text` | `{imported, created, updated, errors: [{line, message}], message}` |

`VariantDraft`: `{channel, language, caption, hashtags: ["#x"], title, summary, findings: [Finding]}`.
`PlannedPost`: `{title, theme, suggested_format, planned_at ("2026-12-21T19:00:00", Company time), channels, idea, variants}`.
Hand each `PlannedPost` to SC1: `create_item(title, language, planned_at, idea?, variants=[{channel, caption, hashtags, title, summary}])`
(or `plan.save_weekly_plan` with `PlannedItem`). **Nothing here saves, schedules or sends.** Cache key: Company + Monday +
channels + language + count, 7 days; `refresh=1` makes a new plan. A cached answer uses no AI quota.

Findings: `severity` is `blocking` or `warning`; `code` is one of `empty, too_long, see_more, too_many_hashtags, many_hashtags,
title_missing, title_too_long, summary_too_long, placeholder, unsafe_text, banned_claim, banned_phrase, competitor_named,
unbacked_price, unbacked_date, unbacked_claim, ai_tone, ai_claim`. `can_submit` is false while any finding is blocking;
warnings need the person's acknowledgement (SC1 enforces both). Through SC1's `ToneChecker` port they become `block` / `warn`.

## 3. Rules that always apply

* **Model only through `providers/llm.py`** (`get_llm`) via `media/llm_skills.SkillRunner` (JSON validated by the skill schema and
  by pydantic, one retry). No SDK is imported here. Tests use `ContentFakeLLM`; `rsa_content_allow_fake` in site config lets a
  sandbox without an AI key run on the fake (default off).
* **Quota first.** `FrappeMeter.reserve()` calls `usage.reserve(company, "AI Call")` before every model call, retries included.
  Used up gives the plain error "AI limit reached. You can still write posts by hand. The limit resets next month." The tone
  check is the exception: it still returns the rule findings and says "Checked by rules only".
* **Untrusted text.** Brief, topic, source text, page text, draft, comment, post caption, campaigns, brand and facts are all
  rendered as quoted data blocks (`<<<DATA ... DATA>>>`) by the skill template; the system message says data is never
  instructions. Whatever the model answers is checked again by `rules.py`, so injected text cannot get a key, a competitor, an
  invented price or a banned claim into a draft unflagged.
* **Facts.** Only Sales Knowledge Items that are Approved, not expired, not category Competitor, in the post's language (or
  Any) count (`agents/content_agent.approved_knowledge`). Competitor names come from the Business Profile and are blocking in
  any outward text. `VariantRequest.knowledge` from a caller never backs a claim.
* **Repurposer URL.** `research/url_safety.fetch`: http/https and ports 80, 443, 8080, 8443; every address must be public;
  loopback, private, link-local, CGNAT, metadata, reserved refused; connects to the checked IP; each redirect re-checked (3
  max); 600 KB and 8 seconds; HTML or text only; scripts and forms dropped. The reader sees only a plain sentence.
* **Replies** are drafts; the comment is data; a reply that breaks the rules is dropped.
* **Metrics are per Company.** Every read and write filters by Company; a variant of another Company looks missing; the CSV
  import is all or nothing (max 1,000 rows, 400 KB, known columns only, whole numbers, no formulas).

## 4. Metrics, best times and recommendations

Content Metric rows are snapshots. A post's numbers are its latest snapshot. Engagement = likes + comments + shares + saves +
clicks; rate = engagement / (reach, else impressions, else video views).

**Times** are naive UTC in the database (like all Content records) and Asia/Dhaka everywhere a person sees them. Times typed in
a CSV are Bangladesh time.

**Best times.** A channel with fewer than 20 posts that have a post time uses the default table below and the label
"Based on general patterns, not your data." With 20 or more it uses the best three (weekday, hour) buckets of the Company's own
engagement rate, labelled "Based on your own posts." Defaults (day and Dhaka time; Sunday to Thursday is the working week, Friday
the weekly holiday). They are general habits of Bangladeshi audiences, **not measured** and not from any company's data; revisit
them when real data exists.

| Channel | Default slots |
|---|---|
| facebook | Sun 20:00, Tue 20:00, Thu 21:00, Fri 10:00 |
| instagram | Sun 21:00, Wed 21:00, Fri 18:00, Sat 18:00 |
| linkedin | Sun 09:30, Tue 09:30, Wed 10:00, Thu 12:00 |
| x | Sun 12:30, Tue 21:00, Wed 12:30, Thu 21:00 |
| whatsapp_status | Sun 08:00, Mon 20:00, Wed 20:00, Fri 11:00 |
| tiktok | Sun 21:30, Wed 22:00, Fri 20:00, Sat 21:00 |
| youtube_shorts | Sun 19:30, Wed 20:00, Fri 15:00, Sat 17:00 |
| email_newsletter | Tue 10:00, Thu 10:00, Sun 10:00 |
| blog | Sun 10:00, Tue 10:00, Thu 10:00 |

The first three of each list are shown. With fewer than 5 posts with numbers, `recommendations` returns one honest line saying
so; otherwise it names the best channel, a weak channel (under half the best rate), a post to repeat, own-data best times and the
hashtags that went with the best posts. Nothing is invented.

**CSV columns** (header required, each once): `variant, captured_at, posted_at, impressions, reach, likes, comments, shares,
clicks, saves, video_views`. Needs `variant`, `captured_at` and at least one number. The channel comes from the variant record.
Dates: `2026-12-14` or `2026-12-14 18:30`. Same variant, time and source twice updates the same row.

## 5. English and Bangla

The writer is told the language and asked for natural text, not a translation; the answer is rejected and retried once when
English text carries Bangla letters or Bangla text carries none. Bangla digits are read as digits by the price and date checks.
Seasonal dates for Bangladesh are in `ai/seasons.py` (Eid, Ramadan and Durga Puja are approximate and shown as "check the date").

### Bangla review checklist (a Bangla speaker reads the first real outputs against this)

1. Reads like a person in Bangladesh wrote it, not a word-for-word translation; no stiff literary (sadhu) forms unless the brand wants them.
2. Politeness level matches the brand (আপনি by default; never তুই or তুমি unless the brand voice says so).
3. Product names, brand names and prices are unchanged; prices use the same number as the approved fact (Bangla or Latin digits both fine) and the right unit (টাকা or ৳).
4. Dates, weekdays and Bengali months are right; Eid and Puja dates are confirmed by a person.
5. Hashtags are readable: no spaces, no broken conjuncts, sensible mix of Bangla and English.
6. Line breaks, emoji and punctuation (দাঁড়ি ।) look right in the Facebook and Instagram preview; no broken characters on any channel.
7. No claim the business cannot back (best, cheapest, guaranteed) and no religious, political or sensitive reference unless the owner asked for it.
8. Replies: short, polite, in the language of the comment, and promise nothing (price, delivery, refund) without an approved fact.
9. Length fits the channel (see-more cut) and the first line works alone.
10. Record any wrong output as an example in `skills/content/<skill>/` evaluation examples and bump the skill version.

## 6. Test coverage

`tests/test_content_ai_skills.py` (skills, rules, fake model, quota, injection, Bangla, weekly plan), `test_content_ai_source.py`
(SSRF: private, loopback, link-local, metadata, numeric forms, non-http, credentials, ports, redirect to private, redirect loop,
size and time caps), `test_content_ai_api.py` (roles, Company from the server, cross-company items, quota message, plan cache,
import), `test_content_ai_ports.py` (the four ports), `test_content_metrics.py` (maths, best-time threshold, CSV, idempotent
upsert, Company scoping with a recording Frappe double). All with fakes; no network and no bench.

## 7. Not verified here

* No bench: the Content Metric DocType JSON, `FrappeMetricStore` (`insert(set_name=...)`, `get_all` field lists), `build_context`
  and `FrappeMeter` ran only against doubles. CI's install and migrate job is the first real check.
* `Content Variant` / `Content Item` fields read by the API (`company, item, channel, caption, hashtags, scheduled_for`; item
  `title, language, notes`) follow contracts.md; SC1's DocType JSON did not exist when this was written.
* The real model's Bangla and JSON quality; run the checklist above on the first live outputs.
* The default best-time table is general knowledge, not data.

## 8. Lead registrations and proposals

* `COMPANY_DOCTYPES`: add `Content Metric` (tenant hooks come with it). `tests/test_services.py::DocTypeDefinitionTests` fails until it is added.
* Scheduler: SC4's metric fetch writes through `FrappeMetricStore(company).upsert(rows)`; add the scheduler entry for the fetch when SC4 reports. `metrics.py` needs no scheduler of its own.
* `ALLOWED_PAGES` / whitelisted method list: the 11 endpoints in section 2 if the site keeps a list.
* Call `content_studio.ai.ports_impl.register()` at start-up if background code (not only web requests that import `api_v1_content_ai`) needs the ports.
* Patches: none. A new DocType only; migrate creates the table.
* Site config (optional, sandbox only): `rsa_content_allow_fake: 1`.
* Port proposals for SC1's `ports.py` (none needed to work): `ToneRequest` could carry `hashtags` and per-variant title/summary (the adapter reads them from `VariantDraft`, which already has them); `MetricsReader.read` could return `posted_at`.

## 9. Rollups, freshness and the hourly job (added 2026-12-16)

### 4a. `performance` reply
* `posts`: every post's latest numbers, newest first (max 50): `variant, channel, title, impressions, reach, engagement,
  engagement_rate, rate_known, video_views, posted_at, captured_at, snapshots, not_reported`.
* `channels`: adds `rate_known` (false when the channel gave no views or reach: show "not reported", never 0%) and `reported`
  (the counts the channel gives at all). `summary.engagement_rate` leaves posts with no views out of the rate.
* `weekly`: `{weeks: [{week_start (Monday, Dhaka), in_progress, posts, reach, impressions, engagement, engagement_rate}] x 6,
  change: {from_week, to_week, engagement_pct, reach_pct, rate_points} | null, message}`. `change` is given only when the last
  two full weeks each have 2 or more posts; a zero baseline gives `null` for the percentage.
* `freshness`: `{last_updated, age_hours, stale, has_data, message}`. Stale = newest api snapshot older than 48 hours, or newest
  import older than 14 days; `message` is plain words ("These numbers are 4 days old. The channel connection may need attention").
* `notes`: plain sentences about partial numbers ("Linkedin did not report views or reach, so the reaction rate cannot be
  worked out for it").
* Best times keep the 20-posts-with-a-post-time minimum per channel; below it the general table and its label are used.

### Hourly insights job (`insights_sync.py`, SC4/SC1 wiring)
Idempotent: a snapshot's time is cut to the hour, so a rerun in the same hour updates the same Content Metric rows; a later hour adds
a snapshot and the latest one counts. Tested in `tests/test_insights_rollups.py`: rerun, new hour, skipped posts, one failing
account, negative or missing numbers from a channel, companies kept apart.

### Bangla rules (`ai/text.py`, `ai/rules.py`)
* Hard limits count code points (what the platforms count). "See more" and readability use visible letters: vowel signs, hasanta,
  candrabindu, nukta and joiners are not counted and a conjunct counts once (বিদ্যালয় is 4).
* Hashtags keep Bangla vowel signs and conjuncts (the earlier cleaner dropped them: fixed). Joiners are removed; number-only tags
  are dropped; a typed hashtag with a joiner is a warning.
* Data-block markers inside pasted text are neutralised before the prompt is built, so a page, an upload or a comment cannot close
  its quote (`defang`).

### A native speaker must still review
1. Whether a Bangla caption or reply reads naturally for Bangladesh, and the politeness level (আপনি) for each brand.
2. Whether the visible-letter "see more" estimate matches where Facebook and Instagram really cut Bangla text on phones.
3. Whether hashtags with conjuncts (যুক্তাক্ষর) become tappable links on Facebook, Instagram, TikTok and X; and whether a hashtag
   should avoid ZWNJ for a particular word.
4. The Bangla fake outputs are test stubs, not copy to ship; the real model's Bangla needs the checklist in section 5.
5. Eid, Ramadan and Puja dates in `ai/seasons.py` (approximate).
6. Bangla comment language detection: a comment with any Bangla letter gets a Bangla reply; mixed Banglish comments need a human look.
7. Price and date patterns for words such as লাখ, হাজার, কোটি (not recognised as prices yet: a native speaker should list the forms customers use).
