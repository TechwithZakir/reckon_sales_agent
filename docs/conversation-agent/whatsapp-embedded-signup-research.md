# WhatsApp Embedded Signup (Tech Provider) research

Researched 2026-12-16 from Meta's public developer docs. Read-only research; no Meta API calls were made.
Meta is moving docs from `developers.facebook.com/docs/whatsapp/...` to
`developers.facebook.com/documentation/business-messaging/whatsapp/...`. Old URLs often still work (some 404). Both are listed.
Anything marked UNVERIFIED was not stated on the pages read.

## 1. Embedded Signup flow today

Sources:
- https://developers.facebook.com/docs/whatsapp/embedded-signup/overview
- https://developers.facebook.com/docs/whatsapp/embedded-signup/implementation

- Embedded Signup v2 and v3 were deprecated on 2026-10-15; sessions asking for them now run as v4. Build for v4.
- Needs a Meta app with the Facebook Login for Business product, owned by a business that accepted the Tech Provider terms (or is a Solution Partner).
- Configuration: in App Dashboard > Facebook Login for Business > Configurations, either use Meta's template "WhatsApp Embedded Signup Configuration With 60 Expiration Token" or make a custom one (login variation "WhatsApp Embedded Signup", products, only the assets and permissions needed). Save the configuration ID (`config_id`).
- JS SDK: load `https://connect.facebook.net/en_US/sdk.js`; `FB.init({appId, version, autoLogAppEvents: true, xfbml: true})`.
- Launch call (as shown by Meta):
  `FB.login(cb, { config_id, response_type: 'code', override_default_response_type: true, extras: { setup: {} } })`.
  The callback reads `response.authResponse.code`.
- `sessionInfoVersion`: UNVERIFIED (not on the current implementation page; older guides used `extras: {feature: 'whatsapp_embedded_signup', sessionInfoVersion: '3'}`; do not rely on it for v4). `featureType`, `setup.feature`, `solutionID`, `preVerifiedPhone`: UNVERIFIED (not on the page).
- Window message event: listen on `window` "message"; accept only if `event.origin` ends with `facebook.com`; `JSON.parse(event.data)`; use when `type === 'WA_EMBEDDED_SIGNUP'`.
  - FINISH (`event: 'FINISH'`, or `'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING'` when the customer connected a number that lives in the WhatsApp Business app): `data` has `phone_number_id`, `waba_id`, `business_id`; may also have `ad_account_ids`, `page_ids`, `catalog_ids`, `instagram_account_ids`, `waba_ids` (multi-WABA only); `dataset_ids` always present, may be empty.
  - CANCEL: `data.current_step` (for example `PHONE_NUMBER_SETUP`).
  - ERROR: `data.error_message`, `error_code`, `session_id`, `timestamp` (ms, string). Keep session_id and timestamp for Meta support.
- The code has a 5 minute time-to-live and is returned only when the customer clicks Finish (closing the popup on the final screen counts as success).
- Allowed domains: App Dashboard > Facebook Login for Business > Settings > Client OAuth settings. Add every domain hosting the flow (including dev) to both "Allowed domains" and "Valid OAuth redirect URIs"; HTTPS only; set "Use Strict Mode for redirect URIs" to Yes. Otherwise the window gets no data.
- Webhook to subscribe at app level: `account_update` (event `PARTNER_ADDED` fires when a customer finishes, with `waba_info.waba_id` and `owner_business_id`).
- The window `message` event and the `code` arrive separately and in either order; the server must correlate them in one session.

## 2. Exchanging the code for a business token

Source: https://developers.facebook.com/docs/whatsapp/embedded-signup/onboarding-customers-as-a-tech-provider
and https://developers.facebook.com/documentation/business-messaging/whatsapp/access-tokens.md

- `GET https://graph.facebook.com/<version>/oauth/access_token?client_id=<APP_ID>&client_secret=<APP_SECRET>&code=<CODE>`. Server-to-server only; Meta says not to do it client-side.
- Response: `{ "access_token": "...", "token_type": "bearer" }`. The token is a "business token" (Business Integration System User access token), scoped to the one onboarded customer.
- `redirect_uri` on the exchange: UNVERIFIED (not mentioned on the current pages). With `FB.login` using `response_type: 'code'`, Meta's older guidance was to omit it; test in sandbox.
- Expiry: Meta does NOT state a lifetime or a refresh method for business tokens (UNVERIFIED). Meta describes them as usable without re-authentication, and system tokens as long-lived. The "60 Expiration Token" config template name suggests expiring tokens are an option in the configuration, so assume the token may expire and may be revoked.
- Detection: error code 190 ("access token has expired") and code 0 (user could not be authenticated) from https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes.md . Treat 190/0 on a customer call as "reconnect needed", mark the connection broken, and ask the customer to run Embedded Signup again (the flow can be re-run to get a fresh code). A third-party source says tokens also die if revoked or assets change.
- Store the token encrypted (Frappe Password field), as an opaque variable-length string; never log it. Send as `Authorization: Bearer`.

## 3. Registering the number

Source: https://developers.facebook.com/docs/whatsapp/cloud-api/reference/registration

- `POST /<phone_number_id>/register` body `{"messaging_product":"whatsapp","pin":"<6 digits>"}`.
- PIN rules: exactly 6 digits. If two-step verification is already on, you must send the existing PIN (resettable). If it is off, your PIN becomes the number's two-step PIN. We must store the PIN (encrypted) per number.
- Limit: 10 register/deregister requests per number per 72 hours; the next gives error 133016 and a 72 hour block.
- Needs `whatsapp_business_messaging`. Number must already be added and verified (Embedded Signup does this). Cloud API only.
- Errors: 133010 number not registered, 133000 previous deregistration failed, 133016 as above.
- Onboarding page order: exchange token, subscribe webhooks, register number, optional test message, then customer adds payment method.
- `POST /<phone_number_id>/deregister` exists (same limits).
- Note: for numbers connected from the WhatsApp Business app (event `FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING`) the flow differs (coexistence; `smb_*` webhooks). UNVERIFIED in detail; read before supporting.

## 4. Subscribing the app to the customer's WABA

Source: https://developers.facebook.com/docs/whatsapp/embedded-signup/webhooks and
https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/manage-webhooks

- `POST /<waba_id>/subscribed_apps` with the business token. Returns `{"success": true}`. Must be done for every customer WABA individually.
- `GET /<waba_id>/subscribed_apps` lists subscribed apps; `DELETE /<waba_id>/subscribed_apps` unsubscribes (use on disconnect).
- Override callback (source https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/override.md):
  - WABA level: `POST /<waba_id>/subscribed_apps` with `{"override_callback_uri": "...", "verify_token": "..."}`. Posting with no body removes the override.
  - Phone level: `POST /<phone_number_id>` with `{"webhook_configuration": {"override_callback_uri": "...", "verify_token": "..."}}`; empty string deletes it.
  - Precedence: phone number, then WABA, then app callback. URL max 200 characters.
  - Overrides cover only `messages`, `message_echoes`, `calls`, `consumer_profile`, `messaging_handovers`, `standby`, group fields, `smb_*`, `history`, `account_settings_update`. They do NOT cover template webhooks (`message_template_status_update`, quality, components, category) or `account_update`, `account_review_update`, `account_alerts`; those always go to the app callback URL.
- Recommendation: one app callback URL for everything and route by WABA id server-side; skip overrides.

## 5. Templates and the 24-hour window

Sources: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview.md ,
.../templates/template-management.md , .../webhooks/reference/message_template_status_update.md

- `GET /<waba_id>/message_templates?fields=name,status,category,language,components&limit=N&status=APPROVED`. Default fields: `name`, `parameter_format`, `components`, `language`, `status`, `category`, `id` (and `sub_category`). Paginate with `paging.cursors.after` / `paging.next`. Statuses seen: APPROVED, PENDING, REJECTED (full list is in the template API reference, UNVERIFIED here); WhatsApp Manager also shows Paused, Disabled, In-Review, Appeal Requested.
- Create: `POST /<waba_id>/message_templates`. Name: lowercase letters, digits, underscore. Unique per language (error 100, subcode 2388024 for duplicates). Categories: MARKETING, UTILITY, AUTHENTICATION.
- Limits: 250 templates per WABA when the business portfolio is unverified, 6,000 when verified; creation capped at 100 per WABA per hour; templates inactive 12 months are archived.
- Webhook `message_template_status_update` (field in `entry[].changes[]`; WABA id is `entry[].id`): `value.event` in APPROVED, REJECTED, DISABLED, FLAGGED, ARCHIVED, UNARCHIVED, DELETED, PENDING_DELETION, IN_APPEAL, LIMIT_EXCEEDED, LOCKED, PAUSED, PENDING, REINSTATED; plus `message_template_id`, `message_template_name`, `message_template_language`, `message_template_category`, `reason`. Reasons include INCORRECT_CATEGORY, INVALID_FORMAT, ABUSIVE_CONTENT, SCAM, PROMOTIONAL, NONE. Also subscribe to `message_template_quality_update`, `message_template_components_update`, `template_category_update`.
- Sync design: full GET on connect and on a schedule (webhooks can be lost; Meta has no API to replay them), webhook updates in between.
- 24-hour customer service window (source https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing.md): opens when the user messages or calls the business, resets on each new user message. Free-form (non-template) messages only inside it. Outside it only approved templates. Sending free-form outside it returns error 131047.
- Related send errors: 132000 variable count mismatch, 132001 template missing or not approved, 132015 paused for low quality, 132016 permanently disabled, 131048 spam-rate restriction, 131049 marketing not delivered for engagement health, 131056 pair rate limit, 130429 throughput exceeded.

## 6. Webhook payload and verification

Sources: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint ,
.../reference/webhooks/whatsapp-incoming-webhook-payload

- Shape: `{ "object": "whatsapp_business_account", "entry": [ { "id": "<WABA_ID>", "changes": [ { "field": "messages", "value": { "messaging_product": "whatsapp", "metadata": { "display_phone_number": "...", "phone_number_id": "..." }, "contacts": [...], "messages": [...], "statuses": [...] } } ] } ] }`.
  - WABA id = `entry[].id`. Phone number id = `value.metadata.phone_number_id`. Template and account events have the WABA id in `entry[].id` and no metadata.
  - Process every entry and every change; Meta may batch up to 1,000 updates per POST.
- GET verification: query `hub.mode=subscribe`, `hub.verify_token`, `hub.challenge`; compare the token, reply HTTP 200 with the challenge as plain text; otherwise 4xx. Sent whenever the callback URL or token is set or edited.
- POST signature: header `X-Hub-Signature-256: sha256=<hex>`, HMAC-SHA256 of the payload with the APP secret. Meta does not say raw vs re-serialized; use the raw request bytes (Frappe: `frappe.request.get_data()`), constant-time compare.
- Retries: immediate, then over 7 days with decreasing frequency; duplicates possible, so dedupe by message id / status id. No history API. Return 200 fast, process in `frappe.enqueue`.
- One callback URL per app: Meta shows a single Callback URL field in App Dashboard > Webhooks. Not stated as a hard rule on the pages (UNVERIFIED wording), but the manage-webhooks page says all subscribed WABAs go to that one URL unless overridden. So the endpoint must be multi-tenant and resolve Company from the WABA id / phone_number_id in the payload (server-side lookup, never from the request).
- Valid TLS certificate required (no self-signed). mTLS optional per app.
- Subscribe the app to fields in App Dashboard: `messages`, `message_template_status_update`, `message_template_quality_update`, `phone_number_quality_update`, `phone_number_name_update`, `account_update`, `account_alerts`, `account_review_update`.

## 7. Permissions, App Review, Tech Provider

Sources: https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers ,
.../solution-providers/app-review.md , .../solution-providers/overview/ , https://developers.facebook.com/docs/development/release/access-verification/

- Permissions: `whatsapp_business_management` (templates, phone numbers, WABA settings, subscriptions) and `whatsapp_business_messaging` (send, media, register). `business_management` is needed by Solution Partners (system user, credit line); for a Tech Provider it is UNVERIFIED as required.
- Advanced Access is mandatory for every permission once other businesses use the app (error 200 on calls to accounts you do not own otherwise). Customers can only grant approved permissions.
- Steps: app with WhatsApp use case and a business portfolio; Business Verification of your business (required before App Review starts); App Review with advanced access; privacy policy URL and app icon/category; Access Verification is a separate Meta process (UNVERIFIED for Tech Provider scope; the Tech Provider page does not cover it).
- Demo videos: one video per permission, plus a written description for each. Management: creating a message template (in your app or WhatsApp Manager). Messaging: sending a message and showing it received in the WhatsApp client. Review averages about 24 hours; can start before Embedded Signup is finished. Requesting unneeded permissions is a common rejection reason.
- Development mode: users with admin, developer or tester role on the app can run Embedded Signup and see the permissions before approval; in live mode only approved permissions show. Test users need developer or admin role. Business-type apps get Standard Access automatically.
- Onboarding volume: 10 new WhatsApp accounts per rolling 7 days, rising to 200 after business verification, App Review and Access Verification (from the overview page).
- Types: Solution Partner (credit line, partner invoices clients, system user token only for sharing credit), Tech Provider (no credit line; clients add their own payment method; Meta bills clients; business tokens), Tech Partner (a Tech Provider that is or can become a Meta Business Partner; clients still pay Meta). Solution Partner is "a lengthy process". We are a Tech Provider.

## 8. Billing

Sources: https://developers.facebook.com/docs/whatsapp/embedded-signup/overview ,
https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing.md

- Tech Provider: each customer adds a payment method to THEIR OWN WABA (WhatsApp Manager > Overview > Add payment method; or Business Settings payments). Meta bills the customer directly; we are not billed and cannot pay for them. Credit line sharing is Solution Partner only.
- Before a payment method is attached, a non-partner customer cannot send (per overview page); onboarding is "complete" only after this step. Our UI must show a clear "add payment method in WhatsApp Manager" step and detect failures.
- Pricing: per delivered message since 2025-07-01 (conversation pricing is gone). Rate depends on category (marketing, utility, authentication, service) and the recipient's country calling code. User-to-business messages are free. Messages within the 24 h window: service messages free through 2026-09-30; from 2026-10-01 each phone number gets 1,000 free service messages per month, then charged; utility inside the window is charged from 2026-10-01 (per the page as read; verify the rate card before telling customers). Free entry point (click-to-WhatsApp ad) windows up to 7 days. Payment method on file required by 2026-09-30 or service messages stop after the free tier.
- Currencies enabled (2026-07-01): USD, AED, ARS, AUD, BRL, CLP, COP, EUR, GBP, IDR, INR, MXN, MYR, PEN, SAR, SGD. BDT is not listed; Bangladeshi customers are billed in one of these (likely USD). UNVERIFIED which currency Bangladesh accounts get.
- Bangladesh (+880) is a standalone market on the rate card from 2026-10-01 (utility and authentication rates lowered). Exact rates: see the rate card (not in page text).

## 9. Graph API version, deauthorization, limits, migration, Bangladesh

- Versions (https://developers.facebook.com/docs/graph-api/changelog/versions): v26.0 released 2026-07-29 (latest, expiry TBD); v25.0 expires 2028-07-29; v24.0 expires 2028-02-18; v23.0 expires 2027-10-08. So v23.0 is still supported until 2027-10-08 but is two versions behind. Note the Embedded Signup pages show `v27.0` in examples while the changelog table fetched lists v26.0 as newest: UNVERIFIED which is truly current; make the version a config value (`WHATSAPP_GRAPH_VERSION`), default to v25.0 or v26.0 after a sandbox test.
- Data deletion callback (https://developers.facebook.com/documentation/development/create-an-app/app-dashboard/data-deletion-callback.md): optional to implement a callback, but the app must give either a callback URL or a deletion instructions URL in App Settings. Callback: HTTPS POST with `signed_request`; verify HMAC-SHA256 with app secret; reply `{"url": "<status page>", "confirmation_code": "<code>"}`. Deauthorize callback: UNVERIFIED (no official page read). Recommend implementing both and, on either, mark the customer's connection revoked, delete the stored business token and unsubscribe the WABA.
- Messaging limits (https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits.md): per business portfolio, not per number; unique users messaged outside a service window per rolling 24 h. New portfolios start at 250; 2,000 after a scaling path (business verification or 2,000 messages to unique users in 30 days with high quality); then automatic 10K, 100K, unlimited. Read via the phone number field `whatsapp_business_manager_messaging_limit` (`messaging_limit_tier` is deprecated).
- Throughput (https://developers.facebook.com/documentation/business-messaging/whatsapp/throughput): default 80 messages per second per number (inbound plus outbound), automatic upgrade up to 1,000; exceeding returns 130429. Error 80007 means WABA API rate limit hit; Meta's own call-per-hour figure was not found (UNVERIFIED; a partner doc cites a very large number, ignore). Error 4 is app-level rate limit.
- Number ownership and migration (https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/support/migrating-phone-numbers-among-solution-partners-programmatically): the customer owns the WABA and number. Migration is initiated by the owner of the destination WABA, one number at a time, not for numbers on the WhatsApp Business app via this route; source and destination must be the same business; destination WABA needs webhooks set up; source two-step PIN may have to be disabled (third-party). A number can be on only one WABA / platform at a time, so a customer moving from another BSP needs migration or a fresh number. Detailed rules UNVERIFIED beyond that.
- Bangladesh: no country block found (a third-party list of blocked regions does not include Bangladesh; may be outdated). No Bangladesh-specific Embedded Signup restriction found (UNVERIFIED either way). Practical risks: international card acceptance for the WABA payment method, business verification documents, +880 pricing market. Confirm with the owner's Meta account.

## API endpoint table

| Method | Path (Graph) | Params / body | Notes |
|---|---|---|---|
| GET | /oauth/access_token | client_id, client_secret, code | Server-side; code lives 5 min; returns business token |
| POST | /{waba_id}/subscribed_apps | optional override_callback_uri, verify_token | Bearer business token; returns success true; empty body clears override |
| GET | /{waba_id}/subscribed_apps | none | Lists apps and their override_callback_uri |
| DELETE | /{waba_id}/subscribed_apps | none | Unsubscribe on disconnect |
| POST | /{phone_number_id}/register | messaging_product=whatsapp, pin (6 digits) | 10 per 72 h; error 133016 |
| POST | /{phone_number_id}/deregister | none | Same limits |
| POST | /{phone_number_id} | webhook_configuration.override_callback_uri, verify_token | Phone-level override (not needed) |
| GET | /{phone_number_id} | fields=display_phone_number,verified_name,quality_rating,whatsapp_business_manager_messaging_limit,webhook_configuration | Health and limit check |
| GET | /{waba_id}/phone_numbers | fields | List numbers of the WABA (UNVERIFIED page read; standard endpoint) |
| GET | /{waba_id}/message_templates | fields, limit, status, after | Paginated template sync |
| POST | /{waba_id}/message_templates | name, language, category, components | Create template (needs management permission) |
| POST | /{phone_number_id}/messages | messaging_product, to, type, text or template | Free-form only inside 24 h window |
| GET | /debug_token | input_token, access_token=app token | Check token validity (standard Graph; UNVERIFIED on WhatsApp pages) |

## Owner questions

1. Is the Meta app (name and App ID) created, and which business portfolio owns it? Is that business verified by Meta yet?
2. Has the owner accepted the Tech Provider terms and started App Review? Which of whatsapp_business_management and whatsapp_business_messaging have Advanced Access?
3. Has Access Verification been completed (it raises onboarding from 10 to 200 new accounts per 7 days)?
4. Can the owner create the Facebook Login for Business configuration and give us the config ID; which token expiry option should the configuration use?
5. Which production domain will host the Embedded Signup page (must be HTTPS, added to Allowed domains and Valid OAuth redirect URIs)? Which callback URL, verify token and app secret handling for the single webhook endpoint?
6. Which Graph API version do they want (v25.0 or v26.0) after a sandbox test, given v23.0 expires 2027-10-08?
7. Privacy policy URL, deletion instructions URL, and app icon for App Review; who records the demo videos?
8. Billing: will customers pay Meta directly with their own card (Tech Provider model)? Does the owner want to become a Tech Partner or Solution Partner for a credit line? Do Bangladesh customers' cards work, and in which currency are they billed?
9. Will customers use new numbers or existing WhatsApp Business app numbers (coexistence flow) or numbers from another BSP (migration)?
10. Does the owner already have a test WABA and test number, and which admin or tester users should be added to the app for pre-approval testing?
