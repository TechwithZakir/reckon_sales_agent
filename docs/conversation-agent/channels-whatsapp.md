# WhatsApp in Conversations (CA3 / WA1)

One live path: the provider app (`frappe_whatsapp`) stores a `WhatsApp Message`; `campaigns.engine.handle_whatsapp` files an
**Incoming** one through `agents.chat.receive_chat` into `conversations.intake.receive_message` (inbox of type WhatsApp, one per
Company; contact = Company + normalised phone, name from `profile_name`; id `wa:<message_id>`, so a retry adds nothing). Outgoing
records and echoes of our own number never enter. The Company comes only from `Sales Agent Settings.whatsapp_account`
(`whatsapp.resolve_company`: exactly one Company per account). Details: `ca3-notes.md`, "WhatsApp: one live path".

## Webhook signature (held until the path is confirmed)

Meta signs every POST with `X-Hub-Signature-256: sha256=<HMAC-SHA256 of the raw body, key = Meta app secret>`. We cannot show that
`frappe_whatsapp` checks it, so `conversations/channels/whatsapp.py` has `enforce_webhook_signature()`:

| Situation | Result |
|---|---|
| Not a POST, or not the webhook path | nothing happens (Meta's GET handshake is never touched) |
| POST, no `meta_app_secret` in Sales Agent Platform Settings | request goes through, a warning is logged ("not verified"; no body, no secret) |
| POST, secret set, signature missing or wrong | 401 (`AuthenticationError`), logged without the body, secret or signature |
| POST, secret set, signature matches the raw body | goes through |

The comparison is constant time, on the raw bytes (`request.get_data()`, never re-serialised JSON).

### Wiring (lead-owned `hooks.py`) - do this only after confirming the path

The path is `POST /api/method/frappe_whatsapp.utils.webhook.webhook` (constant `WEBHOOK_PATH`). **Confirmed from Meta's configuration**
(the lead saw the production callback `https://app.reckon.tech/api/method/frappe_whatsapp.utils.webhook.webhook` with the `messages` field
subscribed). Still verify it on the bench (step 1) before wiring.

**Meta's GET verification (`hub.mode`, `hub.verify_token`, `hub.challenge`) must pass through untouched.** The hook checks POST only, so a
GET to the same path is never blocked, never logged and never needs a signature (a test proves it, even with a secret saved and no
signature header).

1. **Confirm on the bench** (read only, for the code side): `grep -rn "def post\|whitelist\|def webhook" apps/frappe_whatsapp/frappe_whatsapp/utils/webhook.py`,
   and look at the callback URL shown in Meta's webhook settings and in Integrations (WhatsApp). If the path differs (for example a
   `?` query or another module), change `WEBHOOK_PATH` first.
2. Check the app secret is saved (Sales Agent Platform Settings, Meta app secret). Without it the hook only warns.
3. Add the hook next to the existing one (`hooks.py`, line 101 today):

```python
before_request = ["reckon_sales_agent.desk_guard.restrict_sales_agent_desk_request",
                  "reckon_sales_agent.conversations.channels.whatsapp.enforce_webhook_signature"]
```

4. After a deploy, in Meta's console send the test event; a message must still arrive. A forged POST without a signature must get 401.
Rollback: remove the second entry (no data change).

## ES1: each Company connects its own number (Meta Embedded Signup)

We are a Meta Tech Provider with one shared app. A customer Company signs in with Facebook, picks or creates its own number, and we
store its connection in its own record (`Sales WhatsApp Connection`, schema in `es1-schema.md`; needs one migrate). Tenant = Company.

| Piece | Where |
|---|---|
| Every Graph call (code exchange, number info, register with a two-step PIN, subscribe/unsubscribe the WABA) | `providers/whatsapp_signup.py` (`MetaSignup`, fake transport in tests, token only in the Authorization header, no Meta text passed on) |
| Orchestration, states, disconnect, check, `connection_for_account(account)` for webhook routing | `agents/whatsapp_signup.py` |
| Endpoints (managers only) | `api_channels`: `whatsapp_connection`, `whatsapp_signup_setup`, `whatsapp_signup_finish`, `whatsapp_disconnect`, `whatsapp_check` |
| Page | Sales Channels, WhatsApp panel ("Your WhatsApp number"); the Conversations settings card is CA2's `conv_settings.js` and calls the same endpoints |

States (pure `connection_state`): Not connected, Waiting for Meta approval (only when Platform Settings `whatsapp_app_status` is "Not live";
"Unknown", the default, assumes nothing), Connected, Token expired, Disconnected. A working connection is never hidden by the setting.
Connect refuses a number another Company holds. Disconnect unsubscribes (best effort), deletes our token and PIN, keeps every
conversation. Audit rows (`Conv Audit Event`): `whatsapp_connected`, `whatsapp_token_refreshed`, `whatsapp_disconnected`,
`whatsapp_token_expired`, `whatsapp_connect_failed`: ids only, never a token or PIN. The PIN is generated on the server, stored
encrypted and reused for the same number; it is never shown. The shared account ("Default WhatsApp - RTL") is never written: a
WhatsApp Account is only written when it is this Company's own (a regression test pins this). The provider app's `WhatsApp Account.token`
must be a Password field, checked at run time; if not, the connection is refused with a plain message.

Owner questions (not verifiable without Meta or the bench): (1) token lifetime (research: Meta states none; error 190 or 0 means reconnect): we store `expires_in` when Meta gives one and otherwise
treat the token as not expiring until Meta answers error 190 (then "Token expired"); (2) whether the app is live for Embedded Signup
(set `whatsapp_app_status`); (3) the register endpoint's behaviour when a number already has a PIN (we reuse the stored PIN for the same
number; a number with an unknown PIN from elsewhere needs the owner to reset it in Meta). The research note
`whatsapp-embedded-signup-research.md` will settle (1) and (3) when it lands.

### ES1 follow-up: Embedded Signup v4, one number per Company

- `Sales WhatsApp Connection.company` is **not** unique (tenant tests forbid it); `phone_number_id` is unique site-wide. "One connected
  number per Company" is enforced in code: `agents.whatsapp_signup.refusal` (pure) says no to a second connected (or expired) number
  and to a number another Company holds, without naming that Company; `pick_row` chooses the current row (connected, then expired,
  then the latest disconnected). A number another Company disconnected can be taken over.
- The page waits for both the one-time code (5 minutes) and Meta's window message, in either order; Cancel, Error and a timeout each
  show a plain sentence. `FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING` (a number used in the WhatsApp Business app, "coexistence") is
  recognised and answered "cannot be connected yet": the research says that flow differs and is unverified, so it is an owner question.
- The Graph version (`VERSION`) and the FB.login extras (`SIGNUP_EXTRAS`) are set once in `providers/whatsapp_signup.py`.
- Disconnect deletes the token and the PIN (security rule). Owner question: Meta needs the existing two-step PIN when a number that
  already has one is registered again, so reconnecting the same number after a disconnect may need the PIN reset in WhatsApp Manager
  (10 register calls per number per 72 hours; error 133016 has its own plain message). A token refresh does not register again.
- The connect step tells the customer that Meta bills them directly and that they add their own payment method in WhatsApp Manager.
Owner questions kept from the research: token lifetime and refresh (none documented; 190/0 means reconnect), Bangladesh billing
currency, whether the app has Advanced Access for `whatsapp_business_management` and `whatsapp_business_messaging`, coexistence numbers.

## Voice notes

WhatsApp and Messenger voice notes are turned into text before the assistant answers, when speech-to-text is switched on in
the system provider settings. The Sales Agent keeps the text only. Without it, the assistant asks the customer to type.
