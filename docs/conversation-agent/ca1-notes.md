# CA1 notes: the core desk (services, permissions, API)

Owner: sprint CA1. What was built, what the lead must register, config keys, and what is not verified yet.
Written for the lead. Date: 2026-12-14. Nothing is committed; nothing was run on a bench (see "Not verified").

## What exists

`conversations/`: `permissions` `service` `messages` `intake` `assignment` `rules` `canned` `macros` `labels` `teams`
`views` `attributes` `sla` `hours` `csat` `notify` `realtime` `reports` `retention`.
API: `api_v1_conversations.py`, `_messages.py`, `_config.py`, `_reports.py` (every endpoint takes no Company, declares its
method, is rate limited and starts with `@_require_role("<action>")`).
Controllers for the 23 Conv DocTypes plus Sales Conversation and Sales Chat Message. `patches/backfill_conversations.py`.
`agents/chat.py:receive_chat` is now a thin wrapper over `intake.receive_message`.

## Decisions worth knowing

- **Visibility has one source**: `permissions.visibility_groups` returns disjoint AND-groups of Frappe filters. `service.list_rows`
  runs one query per group and merges by `(last_activity_at, name)` (cursor `"<iso>|<name>"`); `groups_to_sql` turns the same
  groups into escaped SQL for the hooks; `can_view` is the same rule on one row. `tests/test_conv_permissions.py` proves the
  three agree for admin, manager, agent and viewer, including on a real SQLite table.
- **Idempotency key** is `c1:` + sha256(company, channel, external id)[:40] in `Sales Chat Message.external_id` (a site-wide
  unique column), so two Companies can never collide. A Meta comment keeps its raw id (needed for the private reply). A legacy
  raw id is also looked up inside the same Company and channel. Later steps of `receive_message` each run in a savepoint; a
  failure is logged (ids only) and the stored message stays.
- **Uniqueness is kept in code under a Company lock** (a `for_update` read of the Company's `Sales Agent Settings` row), not by
  unique indexes (lesson: no `unique=1` on company).
- **Approval is a permission boundary**: a person's reply is its own approval; assistant and rule messages go through
  `agents.policy.decide("answer_routine_question", ...)` (facts: suppression, consent, kill switch) and are Queued or wait as
  "Pending approval". `deliver` re-checks suppression and the kill switch at send time.
- **SLA** and **business hours** are pure functions (own design, nothing from `enterprise/` read). Pause = audit event
  `sla_paused {at}`, resume shifts both due times.
- No Chatwoot code was ported, so `SOURCES.md` needs no new rows.

## Lead requests (exact text; items 1 to 4 were applied by the lead on 2026-12-14, 5 and 6 are done)

1. **`hooks.py`**: point the two conversation hooks at `permissions` and add the two older DocTypes, which are not in
   `CONV_DOCTYPES`:
   ```python
   _CONV_QUERY = "reckon_sales_agent.conversations.permissions.permission_query_conditions"
   _CONV_PERMISSION = "reckon_sales_agent.conversations.permissions.has_permission"
   # and in permission_query_conditions / has_permission add entries for "Sales Conversation" and "Sales Chat Message"
   # that use _CONV_QUERY / _CONV_PERMISSION (today they use the plain tenant filter, which lets an agent list rows of
   # an "Assigned only" inbox in Desk and in exports).
   ```
   Both functions fall back to the plain tenant filter (`reckon_saas_platform.tenant_security`) for every other DocType.
2. **Sales Conversation JSON**: add `deleted_on` (Datetime, read-only, index). Soft delete, the retention job and the lists
   check `frappe.get_meta(...).has_field("deleted_on")`, so until it exists "delete" answers "needs a system update first".
3. **Sales Agent Settings JSON**: add `conversation_retention_months` (Int, default 24, 0 = keep for ever).
4. **Sales Chat Message `channel` Select**: add `Telegram` and `API` (until then both are stored as "Web Chat"; see
   `service.MESSAGE_CHANNEL`).
5. **`tests/test_conv_stubs.py`**: it asserts that every contract function raises `NotImplementedError`; CA1's functions now
   work, so restrict that test to the modules still stubbed (the parameter-name check still holds and passes).
6. **Three old static tests assert the text of the replaced `receive_chat`** and now fail; the behaviour moved into
   `intake.receive_message`. Replace the assertions:
   - `tests/test_conversation_desk.py` `test_inbound_everywhere_opens_the_conversation`, first line: assert
     `"intake.receive_message("` is in `read("agents", "chat.py").split("def receive_chat(")[1]` (old: `"touch_inbound("`).
   - `tests/test_live_inbox.py` `test_every_change_point_notifies_the_team`: assert
     `"notify_inbox(company, prospect)"` is in `read("conversations", "intake.py")` (old: in `agents/chat.py`).
   - `tests/test_lead_details.py` `test_every_inbound_chat_message_runs_the_details_step`: the wrapper computes
     `first = frappe.db.count("Sales Chat Message", {"company": company, "prospect": prospect.name}) == 1` after storing and
     still calls `after_inbound(prospect.name, text, first)`; assert those two strings.
7. Legacy `agents/conversations.py:get` returns an arbitrary conversation per lead once a lead has more than one (D13 allows
   a new one after the reopen window). `touch_inbound` and the old `api_conversations.py` actions should move to the new API
   when the old page goes.
8. Optional: the static security tests (`test_security_api_surface`) now pass for CA1's four files; CA3's
   `api_v1_conversations_public/_inboxes/_help` and CA4's endpoints fail them (guest allowed, secret in a return name,
   no `_company`/role call). Not CA1's files.

## Migrate

Needed for requests 2 to 4 (JSON changes) and for `patches/backfill_conversations.py` (already in `patches.txt`). The patch
is idempotent; rehearse it on a copy of production data first. Soft delete and retention do nothing until `deleted_on` exists.

## Config keys

`Sales Agent Settings`: `kill_switch`, `conversation_retention_months`, `auto_assign` and `chat_agents` (old; the backfill turns
them into a "Least busy" inbox and Online agent rows). Per inbox: `reopen_window_hours` (default 72), `auto_assignment`
(Off, Round robin, Least busy), `max_open_per_agent`, `visibility_mode`, `csat_enabled`, `csat_message`, `sla_policy`,
`business_hours`, `default_team`, `allow_attachments`, `assistant_mode`.

## Not verified (needs a bench or CI)

- Everything database-side: the fake `frappe` in `tests/conv_ca1_support.py` proves the logic only. Real MariaDB behaviour
  (locks, the unique `external_id` race, `between`/`like` filters, datetime precision, rollback to savepoint) is for CI's migrate
  job and a bench run.
- `permission_query_conditions` / `has_permission` against real Desk lists (they delegate to `reckon_saas_platform`, which is
  not installed in the unit environment).
- Cron entries (`sla.check_sla`, `service.wake_snoozed`, `assignment.mark_stale_offline`, `retention.purge_expired_conversations`)
  are exercised only through their pure parts and `wake_snoozed`.
- The time-zone tests are skipped on a machine without a time zone database (Windows without `tzdata`); they pass with it.

## Follow-up 2026-12-15 (finishing CA1)

Done since the first report (all with tests):
- **CA5 findings 05, 07, 08, 09, 10**: "Sending" marker before the channel call (a row found "Sending" is never sent again; older
  than 5 minutes it becomes Failed with a plain message), `attributes.record_consent` (web tick, STOP/UNSUBSCRIBE), fuller
  `export_contact`, `retention.preview_expired`. "Sending" is now in the `delivery_status` options.
- **Files in a reply**: `request_attachment_upload` (checks the inbox, type list and 10 MB, hands out a one-use token),
  `upload_attachment` (the bytes; checked against the announced size and the file's first bytes, then straight to the Company's
  Drive folder "Conversation Files"; nothing stays on the server), `confirm_attachment`, and `send_reply` only accepts references
  the server stored for that person and conversation. `get_attachment` downloads a file from Drive for people who may see the
  message (never for a viewer when the message is private). Only Website inboxes carry reply files: the Email adapter does not
  attach them yet (CA3).
- `storage.service.upload_inbound_attachment` and `trash_file` now exist (the channels called the first and it was missing, so
  inbound files were refused as "Drive not connected"); `erase_contact` now really moves the contact's Drive files to the trash.
- **Rule action `send_webhook`** queues the Company's own Sales Webhook Subscription (`campaigns.webhook_service.deliver`, ids only).
- **Consent in the desk**: "They asked us to stop" button (`set_contact_consent`; a person cannot turn a withdrawal back into
  consent). **Data and privacy** settings page: retention months (admin) and the dry-run counts (`get_privacy_settings`,
  `save_privacy_settings`). "Download their data" button (`export_contact`).
- **Tags become labels** in the backfill patch (old Frappe tags on a conversation; idempotent, tags are left as they were).
- The unanswered-chat reminder in `agents/chat.py` now counts a reply written in the desk as an answer (it only looked at
  `Sales Outreach Message`, so it kept nagging after an agent had replied).
- The contact panel was read flat by the screen but sent grouped by the server; the screen now flattens it (`flatPanel`).

Still open (owner decisions or other sprints):
- Email replies do not carry files (CA3's adapter), nor do WhatsApp/Messenger/Telegram.
- Campaign reply statistics read `Sales Outreach Message`; human replies in the desk are not mirrored there.
- Viewers have no opt-in to private notes; agents do not hold `view_reports` (design table says so).
- Question for the owner: should "Assigned only" inboxes let a team lead see the team's rows? Today only admin and manager see all.

## Tests

`test_conv_permissions` (matrix, SQL on SQLite), `test_conv_service`, `test_conv_intake` (idempotency, reopen window, fault
injection per later step), `test_conv_messages`, `test_conv_assignment`, `test_conv_rules`, `test_conv_sla_hours`,
`test_conv_csat`, `test_conv_reports`, `test_conv_api_v1`, `test_conv_migration`; helper `tests/conv_ca1_support.py`.
Real bugs the tests found and that are fixed: list paging dropped the last row when rows shared a timestamp (list and
`changes_since`), and the CSV export did not neutralise a leading tab or return.

## Follow-up 2026-12-16 (open audit items)

- **O-3 done: the survey send re-checks the kill switch.** `csat.request` already skips a survey when the switch is on, but
  the survey is queued first and sent by a worker later. `messages.deliver` now treats a message as automatic when its sender
  is Assistant or Rule **or** it carries the survey link marker, and fails it with "Automatic messages are paused by the
  Company's kill switch." when the switch is on at send time. Test: `test_conv_messages` kill-switch survey test.
- **O-1 done earlier (commit `7b5661c`):** the download is `get_attachment` (GET, through `respond()`, rate limited, role
  `view`); Company, conversation, private-note (Viewer) and scan state are checked, and the file is read from Drive on
  demand, never kept on the server. It is served as a download (attachment), not displayed. The `nosniff` header is
  Frappe's own default response header; the stored mime is not used because Frappe derives the type from the file name.
- **Drive attachment path checked end to end with fakes:** inbound `storage.service.upload_inbound_attachment` (temporary
  copy removed, idempotent by content), read back by `messages.read_file` (what `get_attachment` uses) and by
  `storage.conversation_files.open_attachment`; another Company, a missing id and a trashed file are all refused.
  Test: `test_drive_conversation_files` (6 tests). Not proven here: the real Google API (needs the owner's Drive account).
- No new screen text, so no Bangla rows were needed.

## Follow-up 2026-12-16 (Merge had no server function)
Browser QA on erpdev found the Merge button called `merge_contacts`, which the server did not have (the screen said "not
ready yet"). Added `api_v1_conversations.merge_contacts` (manager and admin, same role as erase) and
`attributes.merge_contacts`, which reuses `crm_sync.merge_prospects` (conversations, messages, notes, surveys move; nothing
is deleted; the duplicate is marked Merged and can be undone from the CRM merge log). If both people had a contact
profile they are folded into one: asked-to-stop and blocked win, missing details are filled. Needs the next deploy; no
migration. Tests: `tests/test_conv_merge.py`.

## WA2: WhatsApp inside Conversations (2026-12-17)
- **Receipts** (`conversations/wa_status.py`): `on_whatsapp_message(doc)` maps a `WhatsApp Message` status update
  (sent, delivered, read, failed) onto the `Sales Chat Message` we sent, found by the provider message id (Meta's id or
  the record name) inside the Company's hashed `external_id`. The Company comes from the WhatsApp account. States only
  move forward, repeats change nothing, a failure never follows a delivery. Failures become plain sentences from the Meta
  code (24-hour window, number not on WhatsApp, paused sending, template problem, number needs attention); no payload,
  token or number is stored. **Needs a hook line in `campaigns/engine.py` (lead-owned)**: first lines of
  `handle_whatsapp_status`: `from reckon_sales_agent.conversations import wa_status` and `wa_status.on_whatsapp_message(doc)`.
- **Templates** (`providers/whatsapp_templates.py`, `conversations/wa_templates.py`): the adapter reads approved
  `WhatsApp Templates` of the inbox's number (fake in tests). `list_whatsapp_templates` (GET, view) returns the templates
  and whether the 24-hour window is open; `send_whatsapp_template` (POST, reply) checks the template is approved for the
  number, every `{{n}}` is filled (commas removed, the provider list is comma separated), the contact is not blocked, then
  queues it through `messages.queue_template` and normal delivery. Free text in a closed window is still refused by
  `send_reply` ("Send an approved template instead").
- **Needs a field (lead-owned shared DocType)**: `Sales Chat Message.template_json` (Long Text, hidden, read only). Until it
  exists a template send answers "Template messages will work after the next update." and never sends free text.
- Bangla rows are in `translations/conv_ca1_bn.csv` (merge into bn.csv). Pinned-set test in
  `test_conv_failure_injection.py` now lists `queue_template`.
- Not tested live: needs the owner's WhatsApp number and approved templates.
- **Sent outside the inbox (WA2 addendum):** an outgoing `WhatsApp Message` that has no reference record (phone app or the
  provider's Desk form; our own and campaign sends carry a `Sales Outreach Message` reference) is written into the
  Company's WhatsApp conversation whose `source_channel_ref` is the recipient number, once (keyed by Meta id or record
  name; receipts then move it forward). It is an `Outgoing` `Agent` message with `sender_user` empty and
  `Sales Chat Message.account_id = "outside_inbox"`; `list_messages` rows carry `outside_inbox: true`. Nothing is sent or
  queued, the assistant is not woken, the conversation goes to "Human only". No matching conversation: ignored.

## ES2: one Meta app, many Companies' numbers (2026-12-17)
`conversations/wa_routing.py` works out the Company of a WhatsApp webhook message on the server only:
`entry[].id` (WABA id) and `changes[].value.metadata.phone_number_id` are matched with our `WhatsApp Account` records
(`phone_id`, `business_id`; the two must agree, a duplicate phone id is never guessed), then `resolve_company` over
`Sales Agent Settings.whatsapp_account` (an account used by two Companies files nothing). A POST can carry many entries
and changes. Unknown ids are dropped and logged as `unknown_account …last4 #hash` (never the body, number, name or token).
`company_for_doc(doc)` cross-checks the saved record's account against the request's ids when the before_request hook
`note_webhook_targets` is wired. It is NOT wired yet: it is not in `hooks.py`, the lead adds it after the signature check (one app secret covers all ES numbers).
`wa_status.apply` uses the same lookup. The shared account "Default WhatsApp - RTL" resolves exactly as before.
**Lead-owned edit (campaigns/engine.py):** `handle_whatsapp`: `company = wa_routing.company_for_doc(doc)` and
`_account_company(account)` returns `wa_routing.company_for_account(account)`. Tests: `tests/test_conv_wa_routing.py`.

## ES3: sending and templates per Company (2026-12-17)
- **Own number** (`providers/whatsapp_cloud.py`, `conversations/wa_connection.py`): a Company with a `Sales WhatsApp Connection`
  sends text and templates with ITS token and phone number id (Authorization header only; Graph version from site config
  `whatsapp_graph_version`, default the signup module's). `route_for(company)` is Shared (no connection: the provider
  app's account, unchanged), Connected, Token expired or Disconnected. A Company with its own connection that is not
  Connected never falls back to the shared account: the send fails with "WhatsApp needs to be connected again. Use
  Reconnect WhatsApp.". Graph 190, 0 or HTTP 401 marks the connection Token expired once (CA3's `mark_token_expired`) and is
  never retried; other Meta codes become the plain sentences of `wa_status`.
- **Templates**: each Company reads approved templates from its own WABA (`GET /{waba}/message_templates`, paged), cached
  for an hour per Company; `refresh_whatsapp_templates(id)` (POST) reads them again. A `message_template_*` event names the
  WABA in `entry[].id`; the owning Company forgets its cache (unknown WABA: dropped, logged without the body).
- **Receipts for own-number sends** arrive as `statuses[]` in the webhook POST (no provider record exists), so
  `wa_routing.apply_statuses` files them by the number they name, forward-only.
- **API for the thread (CA6)**: `get_conversation` returns `whatsapp: {state: Shared|Connected|"Token expired"|Disconnected,
  reconnect: bool, own: bool}` for a WhatsApp inbox (null otherwise); `list_whatsapp_templates` returns the same as
  `connection`. Show "Reconnect WhatsApp" when `reconnect` is true. Nothing about price is shown or promised.
- **Needs wiring (lead-owned)**: `wa_routing.note_webhook_targets` as a `before_request` hook (after the signature check).
  Without it, template events and own-number receipts do not arrive. No DocType change, no migrate of mine (CA3's
  `Sales WhatsApp Connection` must exist; until then every Company is on the shared path).
- **ES4 fixes (CA5 findings):** `providers/channels._whatsapp` now refuses with a plain reason when the Company has no
  `whatsapp_account` ("Connect your WhatsApp number first.": no message is ever left for the provider app's default, shared
  number) and when it has a `Sales WhatsApp Connection` that is not Connected (expired or disconnected). A Company on the
  shared account must keep `Sales Agent Settings.whatsapp_account` set (Reckon Technologies Ltd. has "Default WhatsApp - RTL").
