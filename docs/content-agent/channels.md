# Social channels: what works, what waits for approval, what the owner must apply for

Written by SC4, 2026-12-14. Code: `reckon_sales_agent/providers/social/` (adapters, fakes), `agents/social.py` (publish clients),
`agents/social_connect.py` (sign-in, token refresh), `agents/social_agent.py` (publish, health, insights port).
Nothing here was run against a real platform: every adapter is tested against realistic JSON from the vendors' documentation
through a fake transport. **Unverified live until the owner connects real accounts.** Vendor limits and prices change: check each
link when applying.

## 1. Status per channel

| Channel | Publish | Insights (impressions, reach, likes, comments, shares, clicks, saves, video views) | Comments (untrusted text) | Health check | Token refresh |
|---|---|---|---|---|---|
| Facebook Page | **Real** (existing client: text, link, picture) | **Real**, needs `pages_read_engagement` (Meta app review for other people's Pages) | Real | Real | Page token does not expire; if Meta cancels it the person reconnects |
| Instagram | **Post by hand** (API needs a public picture URL; that would take media out of Drive) | **Real**, needs `instagram_basic` (+ review) | Real, needs `instagram_manage_comments` | Real | as Facebook |
| LinkedIn | **Real** (existing client, Posts API, picture upload) | **Real**, needs `r_organization_social` (Marketing Developer Platform approval) | Real | Real | Real: refresh token when LinkedIn issued one (60-day access token), else reconnect a week before |
| X | **Stub** ("post by hand"; write needs a paid plan) | Real code, answers "paid plan needed" until the owner has read access | Real code (recent search; paid) | Real | Real (refresh token rotates, `offline.access`) |
| TikTok | **Stub** (Content Posting API needs a TikTok audit) | Real code (`video.list`, needs approval) | None (the Display API has no comment read) | Real | Real (24 h access token) |
| YouTube Shorts | **Stub** (`videos.insert` needs Google OAuth verification and 1,600 quota units) | Real code (`videos.list`, 1 unit) | Real (`commentThreads`, 1 unit) | Real | Real (1 h access token, Google keeps the refresh token) |
| WhatsApp Status | No official API: manual task with the text and file ready (no adapter) | no | no | no | no |

A stub never calls a posting endpoint. `client_for(platform, ...)` raises a plain "post it by hand" error with `manual=True`, which
`publish()` turns into the same manual `ToDo` (text included) that Instagram already creates. Plain wording is in each adapter's
`manual_message()`.

## 2. What the owner must apply for (in this order of value)

1. **Meta app review** (Facebook Page + Instagram): permissions in `META_SCOPES` (already requested at sign-in). Needs business
   verification, a privacy policy URL, a screencast per permission. https://developers.facebook.com/docs/resp-and-review
2. **LinkedIn Marketing Developer Platform** (Community Management API) for `w_organization_social`, `r_organization_social`,
   `rw_organization_admin`. https://learn.microsoft.com/linkedin/marketing/community-management/community-management-overview
3. **YouTube**: create a Google Cloud OAuth client, submit for **OAuth verification** (sensitive scope `youtube.readonly`; later
   `youtube.upload`, which also requires the YouTube API Services audit before uploads can be public). Quota: 10,000 units a day by
   default, an upload costs 1,600 (6 uploads), a read costs 1. https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits
4. **TikTok for Developers**: register the app, request `user.info.basic`, `video.list`; for posting request `video.publish` and pass
   the **Content Posting audit** (until then every post is private). https://developers.tiktok.com/doc/content-posting-api-get-started
5. **X developer account** on a paid plan with read (and write) access; the app must keep OAuth 2.0 with PKCE and `offline.access`.
   https://docs.x.com/x-api/getting-started/about-x-api

Scopes the code asks for today are read-only for X, TikTok and YouTube. When a platform approves posting, add the write scope
(`tweet.write`, `video.publish`, `youtube.upload`) in the adapter's `SCOPES`, replace that adapter's stub `publish`, and flip
`publish_capability` to `api`; also change the channel's `publish_mode` in `content_studio/channel_rules.py` (SC1).

## 3. Keys (bench set-config, names only; values never go in the repo, chat or logs)

| Key | Used by |
|---|---|
| `rsa_social_x_client_id`, `rsa_social_x_client_secret` | X sign-in and refresh |
| `rsa_social_tiktok_client_key`, `rsa_social_tiktok_client_secret` | TikTok sign-in and refresh |
| `rsa_social_google_client_id`, `rsa_social_google_client_secret` | YouTube sign-in and refresh |

Meta and LinkedIn keep using the Sales Agent platform settings fields (`meta_app_id`, `meta_app_secret`, `linkedin_client_id`,
`linkedin_client_secret`, `meta_graph_version`, `linkedin_api_version`, `social_enabled`). Redirect URL for every provider:
`https://<site>/api/method/reckon_sales_agent.api_channels.social_callback`. The sign-in provider ids are `x`, `tiktok_login`
(not `tiktok`, which an older test uses as the "unknown provider" example) and `youtube`.

## 4. Limits and how they are handled

| Channel | Documented limit (verify when applying) | Handling |
|---|---|---|
| Facebook Page | no fixed post cap; call limits per app/user (error codes 4, 17, 32, 613) | `rate`: retry after `Retry-After` or 15 min |
| Instagram | 100 API-published posts per 24 h; error subcode 2207042 | `quota`: retry after 6 h; `ratelimit.DAILY_POST_CAP` |
| LinkedIn | daily app/member caps, HTTP 429 | `rate` |
| X | 429 with `x-rate-limit-reset`; plan caps (17 posts/24 h on the legacy free tier) | wait until reset (max 24 h) |
| TikTok | few requests a minute per user, `spam_risk_too_many_posts` | `rate` / `quota` |
| YouTube | 10,000 units/day; `quotaExceeded` | `quota`; `ratelimit.youtube_uploads_left(units_used)` |

`providers/social/ratelimit.py` is pure: the caller counts posts and units (Frappe records) and asks `may_post`, `next_attempt`.
Retry only for `rate`, `quota`, `unavailable`; never for `reconnect`, `permission`, `review`, `paid`, `content`.

## 5. Failures in plain words

`providers/social/errors.py` maps a vendor's status and error **code** to one of: reconnect, permission, review, paid, rate,
quota, blocked, content, unavailable, rejected. The sentence a person sees is ours. The vendor's message, response body,
URLs and tokens are never copied into an error, a log, a task or a reply. `scrub_message` strips links and the account token
from the older clients' messages before they are stored. Network errors say only "could not be reached".

## 6. Account health

`providers/social/health.py` gives `Healthy | Expiring soon | Expired | Needs reconnect | Needs app review | Rate limited |
Problem` plus a plain message. `check_account()` now records `last_check` / `last_error` as before and also sets
`health_status` / `health_message` **when the Sales Social Account DocType has those fields** (lead: add two Data fields; no
code change needed). `account_health(account)` computes it on demand. Stub channels waiting for approval show Healthy with
"posts are made by hand".

## 7. Insights port

`agents.social_agent.SocialChannelInsights` implements `content_studio.ports.ChannelInsights`
(`supports`, `fetch_metrics(company, account, external_ids)`, `fetch_comments(...)`). `account` is a Sales Social Account name and
must belong to `company` or the call is refused before any request. `MetricRow.variant` carries the platform's post id; the
caller maps it to its Content Variant and stores the row (adapters never touch the database). Call
`agents.social_agent.register_ports()` once at startup to register `channel_insights`. Short-lived tokens (X, TikTok, YouTube) are
refreshed before each fetch. Comment text is untrusted: wrap with `untrusted()` before any model sees it.

### 7.1 Scheduled pull

`content_studio.insights_sync.run_all()` runs hourly (hooks.py). It reads Published Content Variants that have a platform post id
and an account, asks each account only for its own posts (batches of 20), and writes Content Metric rows with source `api`.
How often a post is read: every 3 hours for 2 days, daily up to 14 days, weekly up to 30 days, then never. `captured_at` is cut
to the hour, so a rerun in the same hour overwrites instead of adding. A channel without insights support is skipped; a failing
account is recorded as one plain sentence (never a token or URL) and does not stop the others. Pure logic is tested in
`tests/test_content_insights_sync.py`; no real platform has been called.

## 8. Not done / unverified

* No call has been made to a real platform. Meta retired several Page post metrics in 2025; the adapter uses the current names
  (`post_media_view`, `post_total_media_view_unique`, `post_clicks`) and reads missing metrics as 0. Re-check on a real Page.
* LinkedIn `organizationalEntityShareStatistics` for posts created through the Posts API uses `urn:li:share:` or `urn:li:ugcPost:` ids.
* TikTok PKCE is not used (web flow with client secret). X uses PKCE; the verifier lives in the cache for 15 minutes.
* `publish()` for LinkedIn/Facebook still reads the picture from Frappe `File` (existing, allowed by `ALLOW_FILE`); the
  `media/publishing` service already posts Drive bytes through the same clients.

## 9. Real publish code behind an owner switch (added 2026-12-16, fakes only)

LinkedIn, X, TikTok and YouTube Shorts now have complete `publish()` and `post_status()` methods, tested only against faked HTTP
replies shaped like the vendors' documentation (`tests/test_channel_publish.py`). **Every real call needs owner credentials and
the platform's approval; none has been made.** Until the owner flips a switch, X, TikTok and YouTube Shorts stay stubs and
`content_studio/channel_rules.py` keeps their `publish_mode` at `manual`.

| Channel | Method | Needs before it can run for real | Owner switch (site config, no value in the repo) |
|---|---|---|---|
| LinkedIn | Images API `initializeUpload`, PUT bytes, `POST /rest/posts` (id from `x-restli-id`), `GET /rest/posts/{urn}` | App with Community Management API approved; scopes `w_organization_social`, `r_organization_social`, `rw_organization_admin`; an admin of the page signs in | none (already `auto`) |
| X | `POST /2/tweets` (text only; pictures stay by hand), `GET /2/tweets/{id}` | Developer account on a paid plan with write; app with OAuth 2.0 + PKCE; add scope `tweet.write` to `x.SCOPES` | `rsa_social_publish_x` |
| TikTok | `post/publish/video/init/`, chunk PUT, `post/publish/status/fetch/`; private (`SELF_ONLY`) by default | TikTok app, Login Kit, Content Posting API product, **audit** (until audited every post is private); scope `video.publish` added to `tiktok.SCOPES` | `rsa_social_publish_tiktok` |
| YouTube Shorts | resumable `videos.insert` (private by default, 1,600 units), `videos.list part=status` | Google Cloud project, YouTube Data API enabled, OAuth consent screen verified, API Services audit for public uploads; scope `youtube.upload` added to `youtube.SCOPES` | `rsa_social_publish_youtube` |

Owner steps in order: create the vendor app, enable the product (above), set the keys of section 3 with `bench set-config`, add
the write scope in code (a lead-reviewed change), have a person sign in from Channels, apply for the review, and only after
approval set the switch and ask the lead to change that channel's `publish_mode` to `auto`.

Upload addresses that a vendor's answer returns are used only when they are `https` on the vendor's own domains
(`vendor_upload_url`); anything else stops the post before any bytes are sent.

### Several Facebook Pages

`agents.social_agent.account_for_variant(company, account, platform)` requires the account the variant chose (never a default or
"the first enabled one") and refuses a missing, disabled, other-Company or wrong-platform account. `publish_with_adapter` and
`SocialChannelInsights` use only that account's Page id and token. The Facebook adapter refuses to post with no Page id and
uploads pictures as bytes (no public URL).

### Integrations page cards (X, TikTok, YouTube Shorts)

The Integrations page lists X, TikTok and YouTube Shorts with the state "Not connected", a read-only "Post for me" switch that
shows OFF (it reads `rsa_social_publish_<x|tiktok|youtube>` through `overview().publish_switches`, a yes or no only), the plain
reason "Posts go out by hand until the owner turns this on after <platform> approves the app", and the five owner steps above in
plain words. There is no sign-in button yet and the cards show no token, key or address. Bangla rows: `translations/social_channels_bn.csv`.
