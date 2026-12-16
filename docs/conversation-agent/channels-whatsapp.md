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
