# Runbook: Conversation Agent (inbox, website chat, Help Center, Support assistant)

Who: the platform operator (System Manager) for anything on the server; the Company's Admin for anything in Desk.
Companion docs: `incident-response.md` (severity, communication), `observability.md` (the health page and how alerts are
delivered), `backup-restore.md`, `docs/security/conversation-agent-test-matrix.md` (what is tested, what is not).
Everything below was written from the code and walked through on the in-memory fakes. **No step has been run on a bench.**
Steps that depend on the real stack are marked *(bench)*; confirm them in the sandbox acceptance run first.

**Button and page names below describe the action, not the exact label.** Check the label on the real screen; where a screen
is not built yet (the assistant answer log, the blocked chats list), use the DocType list view in Desk (Conv AI Answer,
Conv Visitor Session) or the API call named in brackets.

Alerts come from `observability/conversations.py` (every 15 minutes, once per alert per 6 hours; thresholds in site config
key `rsa_conv_alert_thresholds`). The alert code is in the Error Log title: find its section below.

## The stop buttons (use these first, undo them after)

| What you want to stop | Where | Effect | Undo |
|---|---|---|---|
| Every automatic message of one Company (assistant and rules) | Sales Agent Settings, **Kill switch** | `deliver` re-checks it at send time, so even a message already queued is not sent | untick it |
| The assistant of one Company | Support assistant page: turn off **Automatic replies**, or set each inbox to **Off** | it keeps drafting only if the inbox mode is Draft; Off means it does not answer | set the mode back; turning Auto reply on again needs the Company Admin and the typed phrase `AUTO REPLY` and is audited |
| One website chat | Inboxes, the website inbox, switch **Enabled** off | the chat frame answers "not found" and sessions stop opening | switch on |
| One leaked or abused chat key | Inboxes, **Replace the chat code** (`rotate_widget_key`) | the old embed code stops working at once; paste the new code on the site | n/a (the old key is gone) |
| One contact | Contact panel, **Block this contact** | no automatic or manual message is sent to them | unblock |
| Everything for a Company, last resort | Disable the Company's Sales Agent access (the module role) | users cannot open Desk pages | restore the role |

## Widget abuse incident (flood, spam, a scripted attacker)

Signal: alert `conv_widget_flood` or `conv_widget_spam`, or a sudden rise of new chats from one website.
First ten minutes:

1. Read the alert: the Company is in the title. It holds counts only.
2. In the Company's Inboxes, open the website inbox, **Chat limits**: lower *New chats per hour* and *Messages per visitor per hour*. A Company can lower these caps, never raise the per-address cap (tested: `test_a_company_can_lower_but_never_raise_the_address_limit`).
3. If one visitor or a few: the spam filter already blocks a session at score 0.85; blocked sessions stay in **Blocked chats** for a person to review. Nothing is deleted.
4. If it continues: ask the proxy or the host firewall to block the address *(bench)*. The app stores only a daily salted hash of the address, never the address; the proxy log is where the address is.
5. Still continuing: replace the chat code (stop button above) and switch the inbox off for an hour.
6. Record in the incident log: time, Company, alert, what was tightened. Do not copy visitor messages into tickets.

What the limits are (defaults in `widget/abuse.DEFAULT_LIMITS`, per hour unless noted): new chats 20 per address and 600 per
inbox; messages 60 per address, 30 per visitor, 3000 per inbox; attachments 12 per address; thank-you ratings 10 per
address; transcripts 4 per address per day. Frappe's own limiter (per endpoint, per address) runs first.
If Redis is down the layered counters fail open (a visitor is never locked out by an outage); only Frappe's decorator and
the proxy remain. Restart Redis; the counters restart empty.

## `conv_widget_spam` / `conv_widget_flood` (alert codes)

`conv_widget_spam`: many sessions blocked in a day. Review **Blocked chats**; if they are real customers, the spam filter
is too strict for that Company (check the honeypot field and that the page is not auto-filling it). `conv_widget_flood`:
many requests refused for coming too fast in one hour. Either an attack or a page that polls in a loop (a broken
embed). Open the website, watch the network tab: the widget polls every few seconds when open and slower when closed.
Needs `Services.on_rate_limited` to be wired (finding F-CA5-11); until then this alert cannot fire.

## Assistant misbehaviour (wrong, rude or leaking answer; handoff storm)

Signal: a staff report, alert `conv_assistant_handoffs` (too many hand-overs), `conv_assistant_blocked` (safety checks
refusing many answers) or `conv_assistant_cost`.

1. **Stop first**: turn Automatic replies off (stop buttons). A wrong answer already sent cannot be recalled; send a
   correction from the conversation and add a note.
2. Open the answer log (Support assistant, **Answers**): each row shows the question, the sources it used, the decision and
   why. Rate the bad one **Wrong** (`review_answer`) so it counts in the review rate.
3. Typical causes and fixes: the article it quoted is out of date (edit or unpublish it, the index follows); a topic must
   never be answered (add it to **Topics always handed to a person**); tone (edit the guidelines); too few sources (raise
   *minimum sources*).
4. If the answer contained something it should not know (another customer, a price list): **treat as a data incident**:
   keep the answer row, follow `incident-response.md`, and check the Company filter of the sources (retrieval is tested
   not to cross Companies: `test_conv_isolation_matrix.AssistantRetrieval`).
5. `conv_assistant_handoffs` high with no complaints: the knowledge base is thin. Look at the questions it handed over
   (the answer log, filter *Handed off*) and write the missing articles.
6. `conv_assistant_blocked` high: the safety checks (unsupported claims, links outside the allowed hosts, a price or
   promise it may not make) are refusing. Read the reasons before loosening anything; none of the checks can be turned
   off in settings.
7. Turn automatic replies back on only after the cause is fixed and a person has tried five test questions in the sandbox
   chat. The Admin types `AUTO REPLY`; the audit row `auto_reply_on` records who and when.

## `conv_assistant_cost` (quota alarm)

The assistant has its own monthly limit (`USAGE_SUPPORT_AI`) separate from lead and media quotas. The alert fires when one
Company's estimated cost today passes the threshold (default 5 USD).

1. Is it a flood of questions (check `conv_widget_flood`) or a loop (the same conversation answered again and again; the turn cap is 8 per conversation)?
2. Lower the Company's monthly limit on the Usage page or switch Automatic replies off (stop buttons). When the limit is reached the assistant stops answering and hands over; it does not queue.
3. The figure is an estimate on the answers, not the provider's invoice: reconcile with the provider's dashboard *(bench)* before telling the customer.

## Channel outage (replies fail, WhatsApp, email or the API webhook down)

Signal: alert `conv_send_failures` (many replies failed) or an agent report "Could not send".

1. Inboxes, the inbox, **Channel health** and **Test the channel** (`test_channel`). The page says plainly what is wrong (key expired, number not approved, the webhook URL answers an error).
2. The failed messages are not lost: they stay in the conversation marked *Not sent* with a one-line reason, and the words are intact (tested: `FI-1`).
3. Fix the cause (reconnect, rotate the key, ask the customer's IT about their webhook). Then open each conversation and press **Try again** (`retry_delivery`), or a manager retries the list. A message that was sent cannot be retried into a second send (tested).
4. If the provider is down for hours, post a notice for staff; do not copy the messages into another channel by hand without telling the customer.
5. For the API channel the customer's server may be down: replies wait in *Not sent*; their retry is on their side.

## `conv_outbound_stuck` / `conv_outbound_backlog`

Replies are queued but not leaving. The oldest has waited more than 10 minutes (stuck) or 50+ are waiting (backlog).
1. Is the background worker running? `bench doctor` and the Queue section of the health page *(bench)*.
2. Is one channel failing slowly (timeouts)? Channel health.
3. Restart the workers (`incident-response.md`). Queued messages are sent once when the workers return: the job key is the message (tested: running the job twice sends once).
4. **Known gap (F-CA5-05):** if a worker was *killed* in the second between the provider accepting a message and the app marking it sent, that message can go out twice after the restart. After killing workers, check the last few minutes of that channel for a duplicate and apologise if there is one.

## `conv_intake_slow`

Customer messages take longer than 30 seconds to appear (p95, web chat and API channels). Check the queue depth and worker CPU
*(bench)*; the message is stored first and every later step (assignment, rules, assistant) is its own step, so a slow
step delays the inbox badge, not the message. Intake never drops a message: a failed later step is logged by name and the
message stays.

## `conv_send_failures` (alert code)

See *Channel outage*. `conv_outbound_stuck`, `conv_outbound_backlog` and `conv_intake_slow` have their own sections above.

## Data erasure request (a customer asks to be forgotten)

1. Identify the contact in the Company that holds the data (the request comes to that Company: it is the data controller). Never search across Companies.
2. **Export first** if the customer also asked for a copy: Contact panel, **Download their data** (`export_contact`). It holds messages, ratings and consent. *Known gap F-CA5-09: notes, assistant answers and chat sessions are not yet in the export; add them by hand from the Company's records until fixed.*
3. Contact panel, **Erase this contact** (`erase_contact`; Admin or Manager). It deletes the messages, internal notes, ratings, read marks, assistant answers and chat sessions for that contact in that Company, makes the conversations anonymous stubs (titled "Erased contact", marked **erased**, set to Resolved and no longer waiting; only the erased mark hides a conversation from the Inbox, its counts and Home, so a live conversation with an odd title is still listed), clears the profile, and asks Google Drive to remove their files.
4. The result shows counts. If it says files are *pending*, Google Drive could not be reached: the data in the database is already gone; repeat the erase later (it is safe to repeat) or remove the files in the Company's Drive. Files are only ever removed from the Company's own Drive.
5. The audit log keeps one row (who, when, counts, no personal data). Tell the customer it is done; for the legal timeline see the Company's own policy.
6. Backups: a backup made before the erase still holds the data until it rotates out (keep the last 3 on the server; see `backup-restore.md`). After a restore from backup, **repeat every erasure made since that backup**. Keep the audit rows' dates for this reason.
7. Other places that may hold the person: the CRM lead (`CRM Lead`), emails in the Company's mail account, the channel provider (WhatsApp, Facebook). Those are separate requests.

## Retention (automatic deletion)

Resolved conversations older than the Company's setting (default 24 months, 0 keeps everything) are hidden first; 14 days
later they are deleted with messages, ratings, assistant answers and Drive files. Assistant answer logs are trimmed after
365 days and ratings after 730 days. The daily job is `retention.purge_expired_conversations`.
Before the first real run on a Company with old data *(bench)*: there is no dry-run button yet (finding F-CA5-10). Count what
would be hidden: Desk list view of Sales Conversation, filter *Status = Resolved*, *Resolved on < today minus the months*.
Take a backup first (`backup-restore.md`). If a conversation was hidden by mistake, clear its *Deleted on* field within the 14 days.

## Restore (database restored from a backup)

1. Follow `rollback.md` and `backup-restore.md`. The Conversation data is in the database only; Drive files are untouched.
2. After the restore: repeat any erasure made since the backup (erase audit rows are gone with the data, so use the incident log); check the Companies' retention settings; check that each inbox's channel credentials still decrypt (they need the site's `encryption_key`).
3. Messages that arrived between the backup and the restore are lost from the database. Website visitors' browsers keep their chat open and will resend unsent messages; WhatsApp and email providers retry for a while; ask staff to check the last hours of each channel.
4. Run the sandbox acceptance steps 1, 3 and 8 on the restored site before reopening the chats.

## Test-only switches must be off on production (before and after every release)

A site config key with "fake" in its name (`rsa_support_fake_llm`, `rsa_fake_embeddings`, `rsa_publish_allow_fake`,
`rsa_content_allow_fake`, `rsa_media_allow_fake`, `rsa_video_fake_*`) makes a fake provider answer. On production that would show
customers invented answers or mark a post as published that never went out. Check on the server, read-only; it prints key names, never values:

```
python3 scripts/prod_config_check.py sites/common_site_config.json sites/<site>/site_config.json
python3 scripts/smoke_test.py --base-url https://<site> --site-config sites/common_site_config.json --site-config sites/<site>/site_config.json
```

Exit 0 = clean, 1 = a flag is set (remove it with `bench --site <site> set-config <flag> 0`), 2 = a file could not be read. Add
`--sandbox` on a sandbox site, where the flags are allowed and only listed.

## Load test (sandbox only)

`scripts/conv_load_test.py widget|inbox ...` (see the file header and `load-test.md`). It refuses the production host,
caps concurrency at 8 and new chats at 18 per run (the widget's own per-address limit is 20 an hour), marks every message
as a load test, and stops on 5% errors, a slow 95th percentile, or the first 429s. Delete the synthetic conversations
afterwards (find them by the first message "Load test message, please ignore" and erase those contacts). Never run it against a customer's inbox.

## What to keep out of tickets and chats

Message text, visitor names and emails, tokens, keys, signed URLs and IP addresses. Use conversation ids and counts. The
alerts and logs are written the same way (tested: `PRV-5`).

### Conversations titled "Erased contact" that are not erased
Erase keeps the lead and only anonymises its contact profile, so the title alone proves nothing. The migration patches `mark_erased_conversations` / `restore_wrongly_titled_conversations` mark a conversation erased only when the lead is gone, or erased in full ("Erased record"), or its contact profile has an anonymised time, and no message is left. Every other conversation with that title keeps its status, gets a proper title (lead name, else channel and date, else "Unnamed contact"), and an empty one has its waiting time cleared. Nothing is deleted.
