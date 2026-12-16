# CA3 notes: channels and the website widget

Owner: sprint CA3. Setup per channel, the files, config keys and what is not verified yet.

## Setup per channel

**Website chat.** Chat and channels → Add a channel → Website chat. Open its settings, add the websites that may show
the chat (one address per line, `https://…`), choose colours and texts, Save, then copy the one-line embed code. With no
website listed the chat is off (the page answers "not found"). "Make a new key" replaces the key; the old code stops working.

**Email.** Needs the Company's email account (Email settings). Add channel → Email → pick the account. Incoming mail is
filed through the existing `Communication` hook (`agents/email_threads._file` calls `channels.email.route_inbound` first).
Threads join by In-Reply-To, then References, then the subject, then the message's own id. Attachments go to Drive and the
Frappe `File` rows are removed. Mail from a robot (auto-reply, bulk) never opens a conversation.

**WhatsApp.** Uses the frappe_whatsapp number already connected. 24-hour reply window; after it only a template.

**Messenger / Instagram.** Connect the Page or account in Integrations first, then pick it. Webhook signatures are checked
by `agents.chat.verify_meta_signature`. Sending goes through `providers.channels.meta_send`.

**Your own app (API).** Add channel → API. "Make a key" shows `rsk_…` once; only a SHA-256 is stored (in `__Auth`, field
`api_key_hash` of the inbox; the last characters in `api_key_hint`). The app posts to
`/api/method/reckon_sales_agent.api_v1_conversations_public.api_channel_post` with the header `X-Reckon-Key: rsk_…` (Frappe v16 answers 401 to an `Authorization` header it does not know, before our code runs) and a JSON
body `{external_id, sender: {id, name, email, phone}, text, thread_id?}`; an optional `X-Reckon-Timestamp` must be fresh
(5 minutes). Replies go to the https web address on the inbox, signed (HMAC over timestamp and body, header from
`webhooks/verify.header_value`) with an `Idempotency-Key`. The address is checked by `research.url_safety.validate_url`
and redirects are not followed.

**Telegram.** A stub: every operation raises `ChannelNotAvailable("Telegram is coming soon…")`. Guide: `channels-telegram.md`.

## Files

`conversations/channels/*`, `conversations/widget/*`, `api_v1_conversations_public.py`, `api_v1_conversations_inboxes.py`,
`www/chat/*`, `www/rate/*`, `public/js/rsa_widget.js`, `rsa_widget_frame.js`, `rsa_rate.js`, `public/css/rsa_widget.css`,
`page/conversation_inboxes/*`, `translations/conv_ca3_bn.csv`, tests `test_conv_channels|widget_session|widget_abuse|widget_api|email_channel|api_channel|widget_front`.

## How the widget stays safe

- The widget is an iframe on our own site, so no CORS is needed. `Content-Security-Policy: frame-ancestors` is set from the
  allowed websites; the browser refuses any other site. An empty list means off.
- The Company is found from the public key (24 letters and digits, publishable) and then from the signed session; never from a
  browser field. Token = `v1.<payload>.<HMAC>`, key from HKDF(site `encryption_key`, inbox). Lives in the body and in the
  frame's localStorage only; no cookie, no URL, no header. One uniform "This chat has ended" for every bad token.
- Guest POSTs take `text/plain` JSON (no CORS pre-flight); GETs are not used.
- Limits per IP hash, session and Company; spam score with honeypot and typing time; spam is dropped silently.
- Uploads are off by default; when on: 5 MB, jpg/png/webp/pdf/txt, magic-byte check, Drive only (via a ticket, the browser
  never sees a Drive id).
- All text reaches the page with `textContent`; links get `rel="noopener noreferrer nofollow ugc"`.

## Config keys

None new in `site_config`. Uses the existing `encryption_key`. Scheduler: `widget.abuse.purge_old_sessions` (daily).
Server must pass the real client address in `X-Forwarded-For` (nginx `proxy_set_header X-Forwarded-For $remote_addr`).

## Not verified (no bench on the build machine)

`frappe.cache.get_value/set_value/delete_value/incrby/expire` signatures; whether `context.headers` or
`frappe.local.response_headers` sets the CSP header from a www page on this Frappe v16 build (the frame sets both: check with
`curl -I https://<site>/chat/<key>/frame`); `Communication.after_insert` behaviour; `get_decrypted_password` for the
`api_key_hash` pseudo field; `make()` threading args for the email reply; `storage.service.upload_inbound_attachment`
(Drive owner; until it exists uploads and email attachments answer "Drive is not connected").

## Requests to the lead

See the sprint report. Short list: `OutboundMessage.recipient_ref`; unique index on `Conv Widget Config.public_key`;
Company-qualified `external_id` in intake; route WhatsApp and Meta webhooks through the adapters and `intake`; a Spam filter
in CA1; Drive `upload_inbound_attachment` / `open_attachment`.

## Spam review queue and human check (CA3 phase 2)

* A message the spam score holds back (or blocks) is no longer dropped. It is kept on the visitor's `Conv Visitor Session`
  (`held_json`, at most 20, text cut to 2000 characters, with the contact details the visitor typed) and shows under
  **Chat and channels > Held messages** (managers only). **Approve** sends it through `intake.receive_message` as a normal
  message (idempotent: same external id) and lets the session back in; **Dismiss** deletes it and its contact details. The
  visitor is told nothing either way. Logic: `conversations/widget/review.py`; API: `list_held_messages`, `review_held_message`.
* Optional **Cloudflare Turnstile** per website chat: `captcha_mode` Off / On suspicion / Always, a site key (publishable) and a
  secret key (Password field, write-only: the page only learns "a secret is saved"). Server check behind
  `providers/captcha.py` (`set_verifier` for tests); fails closed. "On suspicion" asks only when a message scores in the hold
  range (a person who passes is delivered instead of held; a blocked or honeypot message is never offered a challenge).
  "Always" asks before the first message of a session. The server answers 428 with `code: captcha_needed`; the frame draws the
  challenge and resends. The session remembers it passed (`captcha_passed`).
* The Telegram note in the Add channel dialog was shown under every channel type; it is removed. The Telegram adapter is still
  the documented stub (D8), so it stays out of the choices.
* **Migration:** `bench migrate` (new fields `held_count`, `held_json`, `captcha_passed` on Conv Visitor Session; `turnstile_site_key`,
  `turnstile_secret` and a third `captcha_mode` option on Conv Widget Config). No patch needed.
* **Lead to do:** merge `translations/conv_ca3b_bn.csv` into `bn.csv`; add `list_held_messages`, `review_held_message` and
  `providers/captcha.py` (one POST to `challenges.cloudflare.com`) to the security inventories.
* **Drive items (`upload_inbound_attachment`, `open_attachment`) are still open for the Drive owner**: `storage/service.py` has
  no such functions; `channels/base.drive_upload` keeps answering "Drive is not connected".

## Telegram and Drive files (CA3 phase 3)

* **Telegram is built** (`channels/telegram.py`, `providers/telegram.py`): a Company pastes its BotFather token on Chat and
  channels; `connect_telegram` checks it with `getMe`, keeps the token and a random webhook secret encrypted (`__Auth`
  pseudo fields `telegram_token` / `telegram_secret` on the Conv Inbox, never returned), and calls `setWebhook` to
  `.../api_v1_conversations_public.telegram_webhook?inbox=<inbox>` with that secret. Telegram returns the secret in
  `X-Telegram-Bot-Api-Secret-Token`; it is compared in constant time and a wrong, missing or unknown-inbox request gets the same
  401. Text messages from private chats only (groups, bots, edits, photos are ignored). External id is
  `telegram:<inbox>:<chat>:<message>`. Replies: `sendMessage`; 429 keeps Telegram's `retry_after`, 403/401/4xx are permanent.
  Tested with fakes only; no real bot token has been used. Not yet tried against api.telegram.org.
* **Drive files** (`storage/conversation_files.py`): `upload_inbound_attachment` / `open_attachment`, used by
  `channels/base.drive_upload`. Bytes sit in the temporary workspace only during the upload, then the verified copy is in a
  "Conversation Files" folder under the Company's Drive root and the temporary copy is released. Idempotent by content hash.
  Another Company's file id answers the same plain refusal. The Drive module's own files are unchanged.
* **Not done here**: real-browser QA and a migrate on erpdev (needs a deploy, which was not authorised in this session), and
  anything needing the owner's real channel credentials (WhatsApp, Meta, Telegram, SMTP).

## Integrations page sweep (CA3 phase 4)

Every `__()` string on the Integrations page and the Limits block has Bangla (checked by `test_conv_integrations_page`). Setup
steps and reference names from `channel_guide.py` are translated in the page; the rules summary is now built from `done_count` and
`total`. Provider errors go through `plain_error` (Test toast, connect-back, account rows); the tracking test answers are
translated on the server. The old Website chat tile now links to Chat and channels; neither is removed (owner decides).
Bangla for these is in `translations/conv_ca3b_bn.csv` (lead merges into `bn.csv`).

## WhatsApp: one live path (WA1)

**Today's path.** `hooks.py` runs `campaigns.engine.handle_whatsapp` after a `WhatsApp Message` is inserted. It returns at once unless
`type == "Incoming"` (our own sends, type Outgoing, and their delivery receipts never re-enter). The Company comes from
`Sales Agent Settings.whatsapp_account` (one Company per account, server side). A reply to a running sequence goes to
`receive_reply`; anything else goes to `_whatsapp_conversation` -> `agents.chat.receive_chat` -> `conversations.intake.receive_message`
with `default_inbox(company, "WhatsApp", account)`, contact id `normalize_phone(from)` (+880...), external id `wa:<message_id or name>`.
Idempotent: intake hashes `(company, channel, external id)` and also looks up the raw id, so Meta's retries and a second record
with the same `message_id` give no second message. One Conversation per (Company, inbox, contact, thread = phone).

**What was wrong.** `WhatsAppAdapter.parse_inbound` used a different spelling (`8801...` without "+") and a different id (`whatsapp:<id>`),
so anything routed through the adapter would have made a second Conversation and a second copy of every message. It now uses
`canonical_phone` and `external_id` (the live hook's formats), and returns nothing for an Outgoing record or an echo of our own number
(`is_customer_message`). `health()` accepted only a hand-chosen `whatsapp_account`; an inbox made by the first message holds the account
in `external_ref`, so it showed "Choose the WhatsApp number" although connected. Fixed.

**Signature.** The installed `frappe_whatsapp` webhook is not in this checkout, so I cannot prove it verifies `X-Hub-Signature-256`
(its GET handshake uses the verify token; the POST body check is not shown by anything here). What is proven by tests:
`whatsapp.verify_webhook_signature(app_secret, raw_body, header)` (HMAC-SHA256 on the raw body, constant time, fails closed on a missing
secret or header, a re-serialised body, or another secret). It reuses `agents.chat.verify_meta_signature`, the same check the Messenger and
Instagram webhook already makes. For the WhatsApp webhook it needs a `before_request` hook (lead file `hooks.py`) that, for POST to
`/api/method/frappe_whatsapp.utils.webhook.webhook`, reads `frappe.request.get_data()`, takes the secret from Sales Agent Platform
Settings `meta_app_secret` and answers 401 when the check fails. No token or secret is ever logged or returned.

**Inbox list.** `ensure_whatsapp_inbox` (POST, manager only, rate limited, no Company argument) creates the WhatsApp inbox for the chosen
account when there is none; Chat and channels calls it once on load, so the connected number shows with its health text before the first
customer writes. The contact is matched by Company + normalised phone (verified identity) and takes its name from `profile_name`.

**For the lead (`campaigns/engine.py`, not mine).** Nothing is required for correctness today. Optional hardening, in `handle_whatsapp`
after the `type` check: `from reckon_sales_agent.conversations.channels.whatsapp import is_customer_message` and
`if not is_customer_message({"type": doc.get("type"), "from": doc.get("from"), "message": doc.get("message") or doc.get("attach")}): return`
(echo of our own number needs the account's number, which the account record does not hold; Outgoing is already excluded).

### WA1 addendum: one shared account, one inbox per Company

`whatsapp.resolve_company(account, companies)` is the rule: the Company comes only from `Sales Agent Settings.whatsapp_account` on the
server, and only when exactly one Company uses the account; zero or two give None (the message is not filed). Tests also show that the
inbox list holds the WhatsApp inbox, that `channel = WhatsApp` filters by the inbox's channel type, that `receive_chat` goes through
`intake.receive_message` (so a conversation made by the old path is the same `Sales Conversation` the new thread loads), and that
`default_inbox` reuses the Company's WhatsApp inbox (one per Company, under the Company lock).
