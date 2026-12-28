# Conversations: channels and the website widget (CA3)

Recipes for working on `conversations/channels/*` and `conversations/widget/*`.

- **A new channel** = one adapter file in `conversations/channels/` that implements the `ChannelAdapter` protocol
  (`verify_inbound`, `parse_inbound`, `send`, `health`, `can_reply`) and registers in `channels/base.py`. Inbound always ends
  in `conversations.intake.receive_message`. Provider calls live in `providers/`. Keep the adapter importable without Frappe
  (import frappe lazily) so the unit tests run in the plain venv.
- **A guest endpoint** goes in `api_v1_conversations_public.py`: `allow_guest=True, methods=["POST"]`, `@rate_limit`, body
  `text/plain` JSON, answer through `_reply`. The logic lives in `widget/service.py` against the `Store` protocol, so it is tested
  with `tests/conv_widget_fakes.py`. Resolve the Company from the signed session, never from the body.
- **Never**: put the token in a URL, header or cookie; render server or visitor text with `innerHTML`; store customer media
  anywhere but Drive; log a token or message body.
- **A test for a widget rule** uses `World` (two Companies, a recording intake, a fake clock). Always add a cross-Company case.
- Lessons: the Frappe cache API and www header setting could not be checked on the build machine; confirm on a bench.
- **Spam review and captcha**: held messages live in `Conv Visitor Session.held_json` (`widget/review.py`); a Turnstile check is
  `providers/captcha.py` plus `captcha_mode`; the secret is a Password field and is never returned. Test with `World` and
  `w.captcha_answers`. A message to test the "hold" range needs a clock gap (`w.clock.now += ...`) or the burst rule blocks it.
- **Telegram**: `providers/telegram.py` is the only caller of api.telegram.org (never pass library error text on: it holds the token
  address). Webhook secret in `X-Telegram-Bot-Api-Secret-Token`. Customer files: `storage/conversation_files.py`, Drive only.
- **Integrations page text**: every visible string in `sales_channels.js` goes through `__()`, and server step names in
  `channel_guide.py` are translated in the page (`__(st.title)`); `tests/test_conv_integrations_page.py` fails when one has no
  Bangla entry in `bn.csv` or `conv_ca3b_bn.csv`. Provider errors are shown only through `plain_error` (account rows, the Test
  button's toast, the connect-back message). The old Website chat tile links to Chat and channels (both are kept).
- **Website chat card is a pointer**: "Website chat is now in Conversations" opens `conversation-inboxes`; its state comes from the new
  widget through the pure `conversations/widget/pointer.pointer_state` (On with a count, Needs attention when enabled with no allowed
  website, Not connected otherwise). The old settings stay behind "Show the old settings"; nothing is removed yet.
- **WhatsApp is one path**: live hook `campaigns.engine.handle_whatsapp` -> `receive_chat` -> intake. The adapter uses the same spellings
  (`whatsapp.canonical_phone` "+880...", `external_id` "wa:<id>") so nothing is filed twice; Outgoing and our own echoes are ignored
  (`is_customer_message`); `verify_webhook_signature` is the raw-body Meta check (a `before_request` hook must call it for the provider
  app's webhook); `ensure_whatsapp_inbox` makes the inbox for the chosen account. Inbox health reads `whatsapp_account` or `external_ref`.
- **Per-Company WhatsApp (ES1)**: Graph calls only in `providers/whatsapp_signup.py` (fake transport); `agents/whatsapp_signup.py`
  orchestrates and keeps the pure `connection_state`; token and PIN live in `Sales WhatsApp Connection` Password fields and never in audit
  rows, logs or replies; routing asks `connection_for_account(account)`; the shared account is never written.

- Account choice: a Company only keeps its current WhatsApp account or one it connected itself (`agents/whatsapp_signup.may_use_account`, enforced in the Sales Agent Settings controller); manual setup on the Integrations panel is for the system provider.
- Several WhatsApp numbers per Company: one main number in settings, the others are connection rows with their own inbox (`conversations/wa_numbers.py`). Anything that sends, reads templates or marks a token expired must name the number, never "the Company's connection".
- Several Facebook Pages: each Page has its own Messenger inbox (made on its first message, assistant off). Replies need the inbox to be bound to the Page written to.
- "Tell me about your business" is answered from the Company's home, About, services and modules pages (`retrieve.overview`), not by word search. A Company gets this by indexing those website pages; the reply speaks as "we" and never mentions passages.
- Replies are conversational: the model may explain and advise from general knowledge, but every fact about the business comes from passages. Every ordinary (not price, not own-records) question also carries two profile passages (`graph.with_profile`), so input cost per reply is higher.
- The agent sells: discovery, recommendation, doubts, demo and contact details, then a colleague confirms price and order. The Company playbook (`guidelines`) shapes behaviour only; it is not a source of facts. WhatsApp allows 30 automatic replies per chat per hour and 100 per Company.
