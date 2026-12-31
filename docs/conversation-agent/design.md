# Conversation Agent: target design

Status: **approved by the owner 2026-12-14; decisions D1 to D16 accepted as recommended (section 18.1)** (Sprint CA0). Read with `research.md` (licence and clean-room rule), `audit.md`
(what exists), `contracts.md` (frozen function signatures) and `sprint-plan.md` (who builds what).
Sourcing (owner decision 2026-12-14): we may port and adapt **MIT-licensed** Chatwoot core code with its notice kept, never anything under
`enterprise/`; SLA, agent capacity, the whole AI assistant and semantic search are built **clean-room** from public descriptions. The rules, allow-lists
per sprint and port log are in `SOURCES.md`; this design is written from product behaviour and our own needs, not from enterprise code.
Standing decisions from `CLAUDE.md` apply: tenant = Company, Frappe is
the system of record, Drive is the only persistent customer media store, approval is a permission boundary,
provider SDKs only in `providers/`, no secrets or signed URLs in logs.

Names: the product area is **Conversations**. The AI is called **the support assistant** in code and UI (owner
decision D1 may rename it). Our own DocType prefix for new records is `Conv ` (support desk) and `Help ` (help center).

## 1. Goals and non-goals

Goals: a shared inbox for a Company's team (several humans plus an AI) over website chat, email, WhatsApp,
Messenger, Instagram, Telegram (stub) and a public API; a public website chat widget; a public Help Center;
an AI support assistant that answers from the Company's own articles and documents with citations and hands off to a
person; reports, SLA, CSAT; Bangla and English throughout; plain-language UI.

Non-goals (this build): voice/SMS as live chat, video calls, a mobile app, multi-language auto-translation of articles,
embeddings/vector search (lexical retrieval first, see 10.4), per-seat billing, custom code in rules or macros.

## 2. Principles

1. **Company is resolved on the server.** Every public call derives Company from a stored record (widget key to inbox
   to Company), never from a request field. Every service function takes `company` as its first argument and re-checks
   that each record it touches belongs to it.
2. **One place decides who may be contacted.** Anything the assistant or a rule sends to a customer goes through
   `agents/policy.py:decide` (`answer_routine_question` or `send_approved_message`) and `agents/approvals.py`
   fingerprints. No second approval system.
3. **Pure decision functions.** Assignment, visibility, SLA clocks, business hours, retrieval scoring, spam score, rule
   matching and the AI send decision are pure and tested without a database.
4. **Messages are data, never markup.** Customer text, email bodies, article bodies and AI output are stored raw,
   sanitised on the way in where they are HTML, and rendered as text or from a strict allowlist.
5. **Realtime is a hint, polling is the truth.** Events carry ids only; clients fetch the rest through permission checks.
6. **Existing records are extended, not replaced**, so current chats keep working during migration (section 19).
7. **Reuse only what the licence allows.** Core logic may be ported from MIT upstream paths listed in `SOURCES.md` (assignment, automation conditions,
   macros, filters, channel payload parsing, widget and portal behaviour). Where this design says *clean-room* (SLA 5.5, capacity, the assistant
   in section 10, semantic search), nothing is ported. Ported code is reconciled to our security model; it never overrides it.

## 3. Architecture

```
 Customer                 Channels (adapters)               Frappe (system of record)                 Agents
 --------                 -------------------               -------------------------                 ------
 website widget (iframe)  conversations/channels/web.py ┐
 email                    ...email.py                   │   conversations/intake.receive_message
 WhatsApp / Messenger /   ...whatsapp.py, meta.py       ├─> (dedupe, contact match, conversation  ──> rules engine ──> assignment
 Instagram                                              │    find-or-open, store Message, SLA)        SLA clocks, realtime
 Telegram (stub), API     ...telegram.py, api.py        ┘            │
                                                                     ├─> support assistant (LangGraph, runtime/)
 Help Center (www/help)  <── articles, search ───────────────────────┘     retrieve -> answer -> check -> policy.decide
 Agents' desk (Desk pages)  <── api_v1_conversations_*.py (GET read, POST write) + realtime hint
```

New Python package `reckon_sales_agent/conversations/` (not `agents/conversations.py`, which stays for compatibility):

```
conversations/
  types.py            typed contracts (dataclasses)              contracts.py is the frozen part (see contracts.md)
  permissions.py      visibility and action checks (pure core)
  service.py          open/find conversation, status, priority, snooze, assign, labels
  messages.py         add incoming / outgoing / note / activity; attachments metadata
  intake.py           the one entry point every channel uses
  assignment.py       pure pick functions, availability, capacity
  rules.py            rule matching (pure) and the closed action list
  macros.py, canned.py, labels.py, teams.py, views.py, attributes.py
  sla.py, hours.py, csat.py, notify.py, realtime.py, reports.py
  channels/           base.py (interface), web.py, email.py, meta.py, whatsapp.py, telegram.py, api.py
  widget/             session.py (signed tokens), abuse.py (rate limits, spam score), config.py
  helpcenter/         articles.py, portals.py, render.py, search.py, feedback.py, seo.py
  assistant/          knowledge.py, retrieve.py, graph.py, answer.py, policy.py, copilot.py, usage.py
```

## 4. Data model

All DocTypes have `company` (Link Company, required, indexed, set on the server) and are registered in
`constants.COMPANY_DOCTYPES` (lead-owned) so `tenant.validate_company_document` and the permission hooks apply. Field
types are Frappe types. "JSON" means a `JSON`/`Long Text` field validated by a Pydantic model.

### 4.1 Existing records, extended (changes to shared DocType JSON are lead-owned; see sprint plan, step 0)

**Sales Conversation** (many per contact from now on; today one per lead)

| Field | Type | Notes |
|---|---|---|
| `display_id` | Int | Per-Company sequence (`#1042`), unique with `company` |
| `inbox` | Link Conv Inbox | Required for new records |
| `prospect` | Link Sales Prospect | The contact (kept; see 4.3) |
| `status` | Select | Open, Pending, Snoozed, Resolved (replaces Open/Resolved) |
| `priority` | Select | None, Low, Medium, High, Urgent |
| `assigned_to` | Link User | existing |
| `team` | Link Conv Team | |
| `snoozed_until` | Datetime | wake-up job |
| `ai_mode` | Select | existing: Company default / Autopilot / Suggest only / Human only. Kept; mapped to assistant modes in 10.6 |
| `last_channel`, `last_inbound_at`, `handoff_reason`, `resolved_on` | existing | |
| `last_activity_at`, `last_message_preview` | Datetime, Data(140) | list sorting; preview is plain text, never HTML |
| `first_reply_at`, `waiting_since` | Datetime | `waiting_since` = time of oldest unanswered customer message; drives SLA |
| `sla_policy`, `sla_first_response_due`, `sla_resolution_due`, `sla_state` | Link / Datetime / Select (None, Ok, At risk, Breached) | |
| `labels_text` | Small Text | denormalised comma list for list filters; source of truth is `Conv Conversation Label` rows |
| `unread_for_agent` | Int | per-conversation count; per-user read state in `Conv Read State` |
| `source_channel_ref` | Data | thread key (email Message-ID root, WhatsApp wa_id, Meta PSID, visitor session id) |
| `csat_state` | Select | None, Requested, Answered, Skipped |
| `resolved_by` | Select | Person, Assistant, Rule, Timeout |
| `visitor_session` | Link Conv Visitor Session | web chat only |

**Sales Chat Message** (the message row; keep the name)

| Field | Type | Notes |
|---|---|---|
| `conversation` | Link Sales Conversation | Required for new records; backfilled for old ones |
| `message_type` | Select | Incoming, Outgoing, Note (private), Activity (system line, e.g. "assigned to ...") |
| `private` | Check | true only for Note; never delivered |
| `sender_type` | Select | Contact, Agent, Assistant, Rule, System |
| `sender_user` | Link User | agent who wrote it |
| `body_text` | Long Text | plain text (existing `text` kept and mirrored for old code) |
| `body_html` | Long Text | email only, sanitised copy for display, never executed |
| `content_language` | Data | `en`, `bn`, mixed |
| `delivery_status` | Select | Draft, Pending approval, Queued, Sent, Delivered, Read, Failed, Cancelled |
| `delivery_error` | Small Text | plain reason, no tokens |
| `outreach_message` | Link | existing: approval record in `Sales Outreach Message` |
| `reply_to_message` | Link | quote/reply |
| `attachments_json` | JSON | list of `{drive_file_id, name, mime, size, scan_state}`; no URLs |
| `ai_answer` | Link Conv AI Answer | set when the assistant wrote it |
| `mentions_json` | JSON | users mentioned in a note |
| existing | | `channel, direction, kind, sent_at, contact_id, account_id, external_id, post_id, contact_name, prospect` |

### 4.2 New DocTypes (CA1 unless marked)

| DocType | Purpose | Key fields |
|---|---|---|
| **Conv Inbox** (CA3 fields for channel, CA1 owns doctype) | A place conversations arrive: one per website, mailbox, WhatsApp number, Page, Telegram bot, API | `title`, `channel_type` (Website, Email, WhatsApp, Messenger, Instagram, Telegram, API), `enabled`, `social_account` (Link Sales Social Account), `email_account` (Link Email Account), `whatsapp_account` (Data), `external_ref`, `auto_assignment` (Select: Off, Round robin, Least busy), `max_open_per_agent` (Int), `business_hours` (Link), `sla_policy` (Link), `csat_enabled` (Check), `csat_message` (Small Text), `visibility_mode` (Select: All members, Assigned and team, Assigned only), `default_team`, `members` (table Conv Inbox Member), `assistant_mode` (Select: Off, Copilot only, Draft for approval, Auto reply), `away_message` (Small Text, owner-approved static text), `allow_attachments` (Check), `language_default` |
| **Conv Inbox Member** (child) | Who can work in an inbox | `user` |
| **Conv Contact Profile** | Per-contact data that must not touch Sales Prospect JSON | `prospect` (unique with company), `attributes_json`, `consent_state` (Unknown, Given, Withdrawn), `consent_at`, `consent_text_version`, `preferred_language`, `blocked` (Check), `block_reason`, `anonymised_at` |
| **Conv Contact Note** | Notes on a contact (visible to staff, not customer) | `prospect`, `note`, `author` |
| **Conv Label** | Company label master | `title`, `colour` (Select of 10 safe tokens, not free CSS), `description`, `show_on_sidebar` |
| **Conv Conversation Label** | Link row | `conversation`, `label` (unique pair) |
| **Conv Team** | Group of agents | `title`, `description`, `allow_auto_assign`, `members` (table Conv Team Member) |
| **Conv Team Member** (child) | | `user` |
| **Conv Agent Status** | Availability | `user` (unique with company), `status` (Online, Busy, Offline), `auto_offline` (Check), `last_seen`, `capacity_override` |
| **Conv Canned Response** | Quick replies | `short_code` (unique per company, `[a-z0-9_-]{1,32}`), `title`, `body_text`, `language`, `scope` (Company, Personal), `owner_user`, `inbox` (optional) |
| **Conv Macro** | One-click action list | `title`, `visibility` (Company, Personal), `owner_user`, `actions` (table Conv Action: `action`, `params_json`, `idx`) |
| **Conv Rule** | Conversation rule | `title`, `enabled`, `event` (Conversation created, Conversation updated, Message created, Conversation reopened, SLA breached, Idle for N hours), `match_mode` (All, Any), `conditions` (table Conv Condition: `field`, `operator`, `value`), `actions` (table Conv Action), `inbox` (optional), `run_count`, `last_run_at` |
| **Conv Business Hours** | Schedule | `title`, `time_zone`, `days` (table Conv Hours Day: `weekday`, `open_time`, `close_time`, `closed`), `holidays_json` |
| **Conv SLA Policy** | Targets | `title`, `first_response_minutes`, `resolution_minutes`, `only_business_hours` (Check), `applies_to_priority` (Select, optional), `at_risk_percent` (Int, default 80) |
| **Conv CSAT** | One survey | `conversation`, `prospect`, `token_hash` (SHA-256 of one-use token), `requested_at`, `expires_at`, `rating` (Int 1-5), `comment` (Small Text, max 1000), `answered_at`, `agent` |
| **Conv Attribute Definition** | Custom attribute | `applies_to` (Contact, Conversation), `key` (`[a-z][a-z0-9_]{0,31}`), `label`, `data_type` (Text, Number, Date, List, Link, Checkbox), `options`, `show_in_prechat` (Check), `required_in_prechat` |
| **Conv Saved View** | Folder | `title`, `owner_user`, `shared` (Check, managers only), `filters_json` (validated against the filter schema, 5.2) |
| **Conv Read State** | Unread per user | `conversation`, `user`, `last_read_at` |
| **Conv Notification Pref** | Per-user switches | `user`, `on_assigned`, `on_mention`, `on_new_in_my_inbox`, `on_sla_risk`, `email_digest` |
| **Conv Visitor Session** (CA3) | Web visitor, no personal data beyond what they type | `session_id` (random 32), `inbox`, `created_at`, `last_seen`, `ip_hash` (HMAC, not the IP), `user_agent_class` (Data, coarse), `page_url_first` (Data, query string stripped), `spam_score`, `blocked`, `token_version`, `expires_at` |
| **Conv Widget Config** (CA3) | One per Website inbox | `inbox`, `public_key` (24 chars, unique, publishable), `allowed_origins` (Small Text, exact `https://host[:port]` lines; `https://*.example.com` allowed; empty = widget off), `title`, `welcome_text`, `tagline`, `colour` (token), `position` (Left, Right), `launcher_label`, `locale_default`, `prechat_enabled`, `prechat_intro`, `collect_email_mode` (Off, Ask, Required), `consent_text` (Small Text, shown when personal data is asked), `consent_link`, `offhours_mode` (Show away message, Collect email, Hide), `max_new_sessions_per_hour` (Int), `max_messages_per_session_per_hour` (Int), `captcha_mode` (Off, On suspicion), `allow_visitor_attachments` (Check, off), `show_assistant_label` ("AI assistant" disclosure, always on when assistant replies, not editable) |
| **Conv Webhook Subscription** | Outbound events for API channel | reuse `Sales Webhook Subscription`; no new doctype unless CA3 finds it insufficient |
| **Help Portal** (CA4) | A public help site | `title`, `slug` (unique platform-wide, `[a-z0-9-]{3,40}`, reserved list), `default_locale`, `locales` (table Help Portal Locale: `locale`, `title`, `tagline`), `custom_domain` (Data, optional, see 9.3), `logo_drive_file` (Data; see 15), `colour`, `hide_from_search_engines`, `published`, `contact_url`, `show_chat_widget_inbox` (Link Conv Inbox, optional) |
| **Help Category** (CA4) | | `portal`, `locale`, `title`, `slug` (unique per portal+locale), `description`, `position`, `parent_category` (one level only) |
| **Help Article** (CA4) | | `portal`, `category`, `locale`, `title`, `slug`, `summary` (Small Text, used as meta description), `body_markdown` (source), `body_html` (sanitised render, derived), `status` (Draft, In review, Published, Archived), `author` (Link User), `position`, `published_at`, `view_count`, `helpful_yes`, `helpful_no`, `translation_group` (Data, links the same article across locales), `version` (Int), `slug_history_json` |
| **Help Article Feedback** (CA4) | | `article`, `helpful` (Check), `comment` (Small Text max 500), `ip_hash`, `created_at` |
| **Conv Knowledge Source** (CA4) | What the assistant may read | `title`, `source_type` (Help articles, Knowledge item, Uploaded document, Web page, FAQ), `status` (Active, Paused, Processing, Failed), `help_portal` (Link, for Help articles), `drive_file_id` (for documents), `source_url` (Web page; fetched only by the existing safe fetcher), `language`, `last_indexed_at`, `chunk_count`, `error` |
| **Conv Knowledge Chunk** (CA4) | Index rows (derived, rebuildable) | `source`, `ref_doctype`, `ref_name`, `heading`, `text` (<= 1200 chars), `language`, `token_count`, `position`, `content_hash`, `archived` |
| **Conv Assistant Settings** (CA4, one per Company) | | `enabled`, `name_shown` (default "Assistant"), `tone`, `guidelines` (Long Text), `blocked_topics` (Long Text; always handed to a human), `handoff_message`, `auto_reply_enabled` (Check, off), `auto_reply_inside_business_hours_only` (Check, on, **not editable to off** unless owner D5), `auto_reply_min_citations` (Int, default 1), `max_ai_turns_per_conversation` (Int, 8), `auto_resolve_enabled`, `auto_resolve_after_hours` (Int, 24), `copilot_enabled`, `languages` (Select multi: en, bn), `kill_switch_respects_company` (always on) |
| **Conv AI Answer** (CA4) | Audit row for every assistant output | `conversation`, `message`, `mode` (Copilot, Draft, Auto), `question_text` (the customer turn, truncated), `answer_text`, `citations_json` (`[{chunk, ref_doctype, ref_name, score}]`), `retrieval_score` (Float), `model_self_check` (Select: Supported, Partly, Unsupported), `decision` (Sent, Drafted, Handed off, Blocked), `decision_reason`, `tokens_in`, `tokens_out`, `cost_estimate`, `usage_ledger` (Link), `trace_id`, `agent_review` (Select: None, Good, Bad), `review_note` |
| **Conv Audit Event** (CA1) | Who changed what (assignment, status, rule, setting) | `conversation` (optional), `event`, `actor`, `actor_type`, `detail_json`; also written to Sales Agent Activity via `log_activity` |

Retention fields live on **Conv Assistant Settings** and **Sales Agent Settings** (see 16).

### 4.3 Contacts

No second contact store. The **contact is the existing `Sales Prospect`**, which already links to CRM Lead and CRM Contact
(`crm_tenancy.py` rules apply). `Conv Contact Profile` holds conversation-specific extras. A visitor who has not given
details is still a `Sales Prospect` created by `receive_chat` with `source_type` chat (unchanged behaviour, section 2 of
audit risks). "Previous conversations" in the contact panel = `Sales Conversation` rows of the same prospect.
Merging contacts reuses the Data Quality merge and then re-points `Sales Conversation.prospect`.

## 5. Services and lifecycle

### 5.1 Intake (the only way a customer message enters)

`conversations.intake.receive_message(company, inbound: InboundMessage) -> ReceiveResult`

1. Dedupe on `(company, channel, external_id)` (unique index); a repeat returns the stored result.
2. Resolve or create the contact (`Sales Prospect`) using verified identity only (email, phone, platform id); web visitor
   details are unverified and never merge into an existing lead (kept from `chat.py`).
3. Find the open conversation for `(company, inbox, contact, source_channel_ref)`; if the last one is Resolved less than
   `reopen_window_hours` (inbox setting, default 72) ago, reopen it; else create a new one with the next `display_id`.
4. Store the `Sales Chat Message` (Incoming), update `waiting_since`, `last_inbound_at`, preview, unread counts.
5. Run `rules.run(company, event, conversation)` for "Conversation created" or "Message created" / "reopened".
6. Auto-assign (5.3), compute SLA (5.5), write audit events, publish realtime (11), notify (5.7).
7. If the inbox assistant mode is not Off and the conversation is not "Human only", enqueue the support assistant
   (`frappe.enqueue`, `job_id=conv-ai:<conversation>`, `deduplicate=True`); the worker re-checks Company, permission, budget (10).

Steps 1-6 run in the request; step 7 never blocks it. A failure after step 4 never loses the stored message.

### 5.2 Conversation operations

Services (all permission-checked, all write a `Conv Audit Event` and an Activity message line):
`set_status` (Open, Pending, Snoozed with `until`, Resolved), `set_priority`, `assign` (user and/or team), `unassign`,
`add_label`, `remove_label`, `mark_read`, `merge_contacts` (via Data Quality), `delete_conversation` (managers; soft delete
then purge, 16). Resolve sends CSAT when the inbox has it on and the contact consent allows (5.6).

Pending means "waiting for the customer or for the assistant"; a customer reply moves Pending to Open. Snoozed wakes
by `conversations.service.wake_snoozed` (cron, every 5 min) and on a new customer message.

**Filter schema** (shared by the list endpoint and Saved Views), validated, never string-built into SQL:
`{status[], assignee: me|unassigned|user, team, inbox[], channel[], label[], priority[], sla_state[], waiting: bool,
created_between, last_activity_between, text, attribute: {key: value}}`. Allowed fields and operators are a fixed list;
anything else is a validation error. The query is built with the Frappe query builder.

### 5.3 Assignment (round robin may follow the MIT auto-assignment services; capacity limits are clean-room)

Pure: `pick_assignee(candidates: list[AgentLoad], strategy: str, last_assigned: str | None) -> str | None`.
Strategies: Round robin (rotate by last assigned), Least busy (fewest open, then oldest last assignment). Candidates are
inbox members (or team members) with `status == Online`, below `max_open_per_agent`, enabled users of the Company. No
candidate means unassigned plus the "Unassigned" tab count. Contact stickiness (the lead's owner answers its chats)
stays as in `conversations.touch_inbound`, applied first. Manual assignment is always allowed to any Company member
with inbox access; a manager can assign to a team.

### 5.4 Rules, macros, canned responses

Rule event + conditions + actions, evaluated by pure `rules.matches(rule, facts) -> bool`. **Closed action list**
(`ACTIONS` constant): `assign_agent`, `assign_team`, `add_label`, `remove_label`, `set_priority`, `snooze`, `resolve`,
`send_template_message` (a Conv Canned Response with `scope=Company`; goes through policy, 5.8), `add_private_note`,
`notify_team`, `send_webhook` (to the Company's own registered subscription only), `set_attribute`, `mark_pending`,
`run_assistant` (hand the conversation to the assistant). Conditions fields: channel, inbox, status, priority, label,
assignee, team, message text contains / not contains, language, business hours open/closed, contact attribute,
customer's first message, waiting minutes. Loop control: a rule cannot trigger itself or more than 5 actions chain per
event (`rule_depth`); each run recorded in `Conv Audit Event`.
Macros are manual runs of the same action list. Canned responses insert text into the composer only (variables
`{{contact.name}}`, `{{agent.name}}`, `{{conversation.id}}`, whitelisted; no Jinja).

### 5.5 SLA and business hours (SLA is clean-room: it is an enterprise feature upstream; business hours may follow the MIT `working_hour` logic)

Pure: `sla.compute_deadlines(policy, start, hours) -> Deadlines`, `sla.state(deadlines, now, first_reply_at, resolved_at) -> str`,
`hours.is_open(hours, at) -> bool`, `hours.minutes_between(hours, a, b) -> int`. Clocks start at the first customer
message (first response) and at conversation open (resolution); pause while Snoozed or Pending-on-customer. A cron
(every 5 min) marks At risk / Breached, publishes realtime, notifies, and runs "SLA breached" rules.

### 5.6 CSAT

On Resolve (if enabled for the inbox and the contact's consent is not Withdrawn and the channel window allows) the system
sends a fixed, Company-approved CSAT message with a one-use link `/rate/<token>` (token stored as a hash, expires in
7 days, rate-limited, one answer). WhatsApp/Meta windows are honoured (no send outside the window, mark Skipped).
CSAT messages are system messages from a fixed template, not AI text, and still go through `policy.decide` blocks
(suppression, consent, kill switch).

### 5.7 Notifications

Reuse Frappe `Notification Log` plus the realtime event. Triggers: assigned to me, mentioned in a note, new message in a
conversation I own, SLA at risk/breached, handoff from the assistant. `Conv Notification Pref` per user; optional daily
email digest through the existing mail path (system-to-staff mail only). No customer-visible effect.

### 5.8 Outbound path (human and assistant replies)

`messages.send_reply(company, conversation, text, attachments, sender) -> SendOutcome`:
1. Reject if the contact is blocked or suppressed, the channel window is closed (WhatsApp/Meta 24 h, with the template
   alternative offered), or the inbox is disabled.
2. A **human** reply by an authenticated agent: that is the approval (the person is the approver). Store and enqueue delivery.
   The existing `Sales Outreach Message` row is still written, status Approved with fingerprint, so one delivery path
   (`providers/channels.send`, `chat.deliver`) and one audit trail remain.
3. An **assistant** or **rule** reply: `assistant.policy.decide_send(...)` (10.6) returns Auto / Draft / Block. Draft means
   `Sales Outreach Message` in Draft and `delivery_status = Pending approval`; an agent approves in the composer.
4. Delivery is a background job through the channel adapter; the worker re-checks Company, suppression, kill switch.
   Failure sets `delivery_status = Failed` with a plain reason and keeps the text for retry.

## 6. Pages (Desk pages, purpose-built, never default Frappe forms)

All UI text in `__()` with English and Bangla translations; plain language per `docs/plain-language-ui.md`.
Layout and mobile rules in `docs/language-and-guided-ui.md` apply. Icons: our own SVG set.

| Page (route) | Sprint | Contents |
|---|---|---|
| **Conversations** (`sales-inbox`, rebuilt in place) | CA2 | Three panes. Left: tabs **Mine / Unassigned / All** with counts, search, filter chips, saved views ("Folders"), label and team lists, inbox switcher, priority and SLA badges, unread dot, server-paged list (30 per page, infinite scroll). Middle: header (contact, status menu, priority, assign to person/team, labels, snooze, resolve), message thread (customer, agent, assistant with "AI" tag and citations, private notes with a different background and "Only your team sees this", activity lines, delivery status), composer with **Reply / Private note** tabs, canned responses (type `/`), macros menu, attachments (when allowed), "AI suggestion" box, send needs a click (Enter to send optional), @mention. Right: contact panel (details, attributes, labels, notes, conversation participants, previous conversations, open CRM lead link, consent state), conversation information, and the **Copilot** tab (suggested reply with sources, summary, rewrite, translate). Mobile (<768 px): one pane at a time with back, bottom action bar. Keyboard shortcuts documented in a help overlay. Live/Syncing indicator kept. |
| **Conversation Settings** (`conversation-settings`) | CA2 | Tabs: People (agents, availability defaults, roles shown read-only), Teams, Labels, Canned responses, Macros, Rules, Business hours, SLA, CSAT, Attributes, Notifications, Data (retention and deletion, 16). Each tab is a purpose-built list+editor, with plain-language help. |
| **Conversation Reports** (`conversation-reports`) | CA2 | Volume, first response time, resolution time, by agent, team, label, channel, SLA hit rate, CSAT, assistant stats (answered, handed off, auto-resolved, cost). Date range, CSV export for managers. |
| **Inboxes and Channels** (`conversation-inboxes`) | CA3 | List of inboxes with health; create wizard per channel (Website, Email, WhatsApp, Messenger, Instagram, Telegram (stub), API). Website inbox: widget settings with live preview, **embed snippet** (copy button), allowed websites, pre-chat form, hours, consent text, abuse limits. API inbox: key create/rotate (shown once), webhook URL, test event. Links to existing Integrations page for OAuth connections. |
| **Help Center** (`help-center`) | CA4 | Portals, categories (drag order), article list with status and search. |
| **Article Editor** (`help-article`) | CA4 | Title, summary, category, locale, Markdown editor with toolbar and side-by-side preview, slug, translation links, publish/unpublish/archive, version history, "Used by the assistant" indicator. |
| **Support Assistant** (`support-assistant`) | CA4 | Turn on/off and mode per inbox, guidelines and blocked topics, knowledge sources (add article set, document, web page, FAQ), index status, **Test it** playground (answers with citations, no sending), "Answers to review" queue (good/bad), usage and limit meter, kill-switch explanation. |
| Public: `/chat/<public_key>/frame` and `/chat/<public_key>` | CA3 | Widget iframe page and full-page chat (www). |
| Public: `/help/<portal>/...` | CA4 | Help Center (section 9). |
| Public: `/rate/<token>` | CA3 | One-click CSAT page. |

### 6.1 Owner's visual concept for the Conversations page (CA2 target; our own CSS and icons, not copied artwork)

Light theme matching the Aura look, with a dark variant through theme variables (colour tokens only, no hard-coded colours). Three panes:

**Left rail.** Workspace/Company switcher at the top. Search box with a compose (new conversation) button. **My Inbox** with an unread count. Group
**Conversations**: All Conversations, Mentions, Participating, Unattended. **Folders** (saved filters, for example Tech queue, API, Login, Escalations,
Billing queue, Open bugs; Company-defined). **Teams**. **Channels**: one entry per connected inbox (Website, Facebook, Instagram, WhatsApp, Email, API,
plus any others). At the bottom the signed-in agent with an **availability dot** (Online, Busy, Offline) that opens the status menu.

**Middle pane (list).** Title "Conversations" with a status chip (Open by default), filter, sort and collapse buttons. Tabs **Mine (n) / Unassigned (n) / All (n)**.
Each conversation card shows: channel icon and inbox name; assignee name at the top right; contact avatar with a small channel badge; contact name;
relative time; last-message preview with a reply-arrow when the last message was ours; unread badge; coloured label chips; priority icon; and an
**SLA countdown chip** (for example "5h 51m", turning red when breached).

**Centre pane (thread).** Header: avatar, contact name, `#id`, inbox, SLA timer, a **Resolve split button** (Resolve, Snooze, Reopen) and an overflow
menu. Two tabs: **Messages** and **Customer dashboard** (CRM lead/contact data, orders and activities from CRM). Bubbles: customer grey on the left, agent
blue on the right with agent avatar and delivery ticks (Sent, Delivered, Read, Failed). System activity lines (assigned, priority changed, label added).
**Private notes** in a distinct warm colour with a lock icon and @mentions. **Composer:** Reply / Private note toggle, rich-text bar (bold, italic,
list, link, code), emoji, attach, voice note (only where the channel supports it and Drive is connected), signature, canned response by typing `/`, an
**AI assist** sparkle button (rewrite, summarise, suggest reply: the copilot, section 10.7) and Send with a shortcut hint. Side buttons toggle the list
and the contact/details pane.

**Right pane (contact and details).** Contact card: avatar, name, role or bio, email and phone with copy buttons, company, location, social links, and
actions (start conversation, edit, merge, delete). Collapsible sections: **Conversation actions** (assigned agent, assigned team, priority,
conversation labels with add), **Macros**, **Conversation participants**, **Contact attributes**, **Conversation information**, **Previous conversations**.

Also required: keyboard shortcuts (documented in a help overlay), mobile layout showing one pane at a time with back navigation, all wording in plain
language with Bangla, rich text stored as sanitised plain text/limited markup (never raw HTML from the browser), and every server string inserted as text.
Pane widths, collapse state and the folded rail are remembered per user (the existing dock preferences pattern in `sales_inbox.js`).

## 7. Endpoints

Style: `api_v1_conversations_<area>.py`, `@frappe.whitelist(methods=["GET"])` for reads and `["POST"]` for writes, typed
arguments, Company from the server (`tenant.current_company()`), plain error messages through `SalesAgentError`
(`contracts`), `rate_limit` on writes, JSON responses `{ok, data|error}` consistent with `api_v1_inbox.py`. Method path:
`reckon_sales_agent.api_v1_conversations_<area>.<fn>`. A manager-only write is marked (M).

**`api_v1_conversations.py` (core, CA1)**

| Method | Function | Purpose |
|---|---|---|
| GET | `list_conversations(filters, tab, cursor, limit)` | Server-paged list; `tab` is mine / unassigned / all; returns `ConversationRow[]`, counts, next cursor |
| GET | `get_conversation(id)` | Header, labels, SLA, contact summary |
| GET | `list_messages(id, before, limit)` | Thread page, notes included only for staff |
| GET | `list_changes(since)` | Polling fallback: ids changed since a cursor |
| GET | `get_counts()` | Tab and inbox counts |
| GET | `contact_panel(id)` | Attributes, notes, previous conversations, consent |
| POST | `set_status(id, status, until)`, `set_priority(id, priority)`, `assign(id, user, team)`, `unassign(id)` | |
| POST | `add_label(id, label)`, `remove_label(id, label)`, `mark_read(id)`, `mark_unread(id)` | |
| POST | `add_contact_note(prospect, note)`, `set_contact_attributes(prospect, values)`, `set_contact_blocked(prospect, blocked)` | |
| POST | `delete_conversation(id)` (M) | soft delete |

**`api_v1_conversations_messages.py` (CA1)**

| Method | Function | Purpose |
|---|---|---|
| POST | `send_reply(id, text, attachments, reply_to)` | human reply |
| POST | `add_note(id, text, mentions)` | private note |
| POST | `approve_draft(message)`, `edit_draft(message, text)`, `discard_draft(message)` | pending approval |
| POST | `retry_delivery(message)` | failed send |
| POST | `run_macro(id, macro)` | |
| GET | `list_canned(search, inbox)` | for the `/` picker |
| POST | `request_attachment_upload(id, name, mime, size)` / `confirm_attachment(id, upload)` | Drive-backed (15) |

**`api_v1_conversations_config.py` (CA1, all (M) writes, reads for staff)**
`list/save/delete` for: `labels`, `teams`, `canned_responses`, `macros`, `rules`, `business_hours`, `sla_policies`,
`attributes`, `saved_views` (own views not (M)), `notification_prefs` (own), `agent_status` (`set_my_status`, `list_agents`).

**`api_v1_conversations_reports.py` (CA1)**: `overview(range)`, `by_agent`, `by_team`, `by_label`, `by_channel`, `sla`, `csat`, `assistant`, `export_csv` (M).

**`api_v1_conversations_inboxes.py` (CA3)**: `list_inboxes`, `get_inbox`, `save_inbox` (M), `delete_inbox` (M), `get_widget_config`, `save_widget_config` (M), `rotate_widget_key` (M), `embed_snippet(inbox)`, `create_api_key(inbox)` (M, key shown once), `rotate_api_key` (M), `channel_health(inbox)`, `test_channel(inbox)`.

**`api_v1_conversations_public.py` (CA3, guest, POST only, `text/plain` JSON bodies, never tokens in URLs)**
`widget_open(public_key)`: returns config and a signed session token; `widget_send(token, text, attachments?, prechat?)`;
`widget_poll(token, after)`; `widget_seen(token, up_to)`; `widget_attach_begin/finish` (only when allowed);
`csat_submit(token, rating, comment)`; `api_channel_post(...)` (API key in `Authorization` header, server to server).

**`api_v1_conversations_help.py` (CA4)**: admin `list/save/publish/archive` for portals, categories, articles, `article_versions`, `article_preview`, `import_knowledge`; public `help_search(portal, q, locale)` and `help_feedback(article, helpful, comment)` (guest, rate-limited). Public pages themselves are `www` routes.

**`api_v1_conversations_ai.py` (CA4)**: `get_assistant_settings`, `save_assistant_settings` (M), `list_sources`, `add_source` (M), `reindex_source` (M), `pause_source` (M), `playground(question, locale)`, `suggest_reply(id, instruction)`, `summarize(id)`, `rewrite(id, text, tone)`, `translate(id, text, to)`, `suggest_labels(id)`, `list_answers_for_review`, `review_answer(answer, verdict, note)`, `usage_summary`.

Webhooks in: existing `api_channels.meta_webhook`, WhatsApp handlers; they call `intake.receive_message`. Old
`api_conversations.py` methods stay until CA2 ships, then are removed in a lead cleanup commit.

## 8. Channels and the website widget

### 8.1 Channel adapter interface

Provider SDKs stay in `providers/`; adapters in `conversations/channels/` translate between a channel and our typed model.

```python
class ChannelAdapter(Protocol):
    channel_type: str
    capabilities: ChannelCapabilities       # attachments, reply_window_hours, templates, typing, read_receipts
    def verify_inbound(self, request: RawInbound, inbox: InboxRef) -> bool: ...
    def parse_inbound(self, request: RawInbound, inbox: InboxRef) -> list[InboundMessage]: ...
    def send(self, inbox: InboxRef, message: OutboundMessage) -> SendResult: ...
    def health(self, inbox: InboxRef) -> ChannelHealth: ...
    def can_reply(self, conversation: ConversationRef, now: datetime) -> ReplyWindow: ...
```

Registry `channels.base.get_adapter(channel_type)`. Rules: signature/secret verified before parsing; adapters never
touch the database directly (they receive and return dataclasses; `intake` writes); retries are idempotent on
`external_id`; all errors become plain `ChannelError` text without tokens.

| Channel | Status in this build |
|---|---|
| Website | New iframe widget (8.2), CA3 |
| Email | Extend `email_threads.py`: any message to the inbox's mailbox becomes a conversation (unknown senders create a contact), threading by `In-Reply-To`/`References` then subject, sanitised HTML, attachments to Drive, outbound through the Company's Email Account. |
| WhatsApp | Existing providers (Whatchimp, Twilio, WhatsApp Cloud paths as already wired), 24 h window and templates reused |
| Messenger, Instagram | Existing Meta webhook and `deliver`, wrapped as an adapter |
| Telegram | **Documented stub**: adapter skeleton and `docs/conversation-agent/channels-telegram.md` (bot token setup, webhook secret header check, 429 handling). Switched on in a later sprint if the owner asks (D8). |
| Public API | Inbound `api_channel_post` with Company API key (hashed in DB, per inbox, rotatable); outbound via `Sales Webhook Subscription` signed with HMAC (existing). |
| SMS, voice | Stay on the lead timeline, outside this build |

### 8.2 Website widget: delivery and security model

**Delivery.** The embed snippet is one line:
`<script src="https://<site>/assets/reckon_sales_agent/js/rsa_widget.js" data-key="<public_key>" async></script>`.
The loader (a few KB, our own code) injects an `<iframe>` pointing at `https://<site>/chat/<public_key>/frame` and handles
open/close and resize with `postMessage` (messages checked on `event.origin`). The chat UI, the token and every API call
live **inside our own origin**, so: (a) the host page's scripts cannot read the token or messages; (b) no CORS is needed
for visitor calls; (c) the frame response carries `Content-Security-Policy: frame-ancestors <allowed origins>`, so the
**browser itself enforces the origin allowlist**. The static asset path is used instead of a `www` route because it is
cacheable and versioned (`?v=`); the frame and full-page chat are `www` routes. The current Shadow-DOM script
(`reckon_webchat.js`) keeps working until its key is migrated (19).

**The public key** (`public_key`) is publishable and identifies a **Conv Widget Config**, hence an inbox, hence a Company,
on the server. It is not a secret and grants nothing beyond "open a new anonymous session on an allowed site".

**Controls**

| Threat | Control |
|---|---|
| Tenant spoofing | No request field names a Company. Key to config to inbox to Company, all looked up server-side; mismatch returns a uniform 404. |
| Embedding on a hostile site | `frame-ancestors` from `allowed_origins` (exact origin match, optional `https://*.example.com`). Empty list = widget off (a change from today). The frame refuses to start on `localhost` unless the Company adds it. |
| Session theft / forging | Signed visitor session token: `v1.<base64url(payload)>.<base64url(HMAC-SHA256)>`, payload `{sid, inbox, iat, exp, tv}`; key = HKDF from the site `encryption_key` and the inbox name, so tokens from one inbox are invalid for another; `tv` is checked against `Conv Visitor Session.token_version` for revoke. Constant-time compare. Lifetime 24 h sliding, hard cap 30 days. Token sent in the **POST body**, never in a URL, header log, or cookie (no CSRF surface). Stored in the iframe origin's `localStorage`. |
| Reading another visitor's thread | Every poll takes the token; thread = `conversation.visitor_session == sid` only. |
| Flooding and spam | Layered: Frappe `rate_limit` per IP; per-session and per-Company-per-hour caps from Widget Config (defaults 30 messages, 20 new sessions per IP-hash per hour); message length 2000; at most 1 open conversation per session; honeypot field and minimum typing time; pure `abuse.spam_score(text, history, signals)` (link count, repeated text, known spam phrases, rapid cadence) over a threshold sets `blocked` on the session and hides the thread from the Unassigned tab (a "Spam" filter lets staff review); optional challenge (captcha provider through `providers/`, off by default, D6). IPs are stored only as an HMAC hash with a daily-rotating salt for abuse counters and are not exported. |
| Resource exhaustion | `widget_poll` is cheap (index lookup), long-poll avoided; poll interval 4 s open, 20 s idle, stopped when closed; server hints `retry_after`. |
| File upload abuse | Off by default (`allow_visitor_attachments`). When on: only if the Company has Drive connected, allowlisted types (jpg, png, webp, pdf, txt), magic-byte check, 5 MB each, 3 per message, antivirus hook (`scan_state`; unscanned files are not downloadable by agents until scanned or a manager overrides), stored **only in the Company's Drive**, never served from our origin as inline content (`Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`), agent downloads through a short-lived authenticated proxy; no signed URL is logged. |
| XSS | Messages stored raw, rendered with `textContent`; links auto-detected with `rel="noopener noreferrer nofollow ugc"` and `http(s)` only; email HTML passes a tag/attribute allowlist sanitiser and is shown in a sandboxed `<iframe sandbox>` or as text; no `javascript:`, no inline event handlers; Desk page escapes everything (`frappe.utils.escape_html` / text nodes). |
| Prompt injection | Customer text and article text are untrusted: wrapped with `providers.llm.untrusted()`, never in the system prompt; assistant output is plain text with citation ids; it has no tool that sends, deletes or reveals data (10.5). |
| Privacy | Consent text shown before personal data is asked; no third-party cookies; first-party storage in the iframe only; no fingerprinting; visitor page URL stored without query/fragment. |
| Cross-site reads | The iframe pages are `X-Frame-Options`-free but CSP-guarded; JSON endpoints answer same-origin only (no `Access-Control-Allow-Origin` except the API channel, which uses an API key and no cookies). |
| Availability | Widget config response cached 60 s; kill switch (Company `kill_switch`) turns assistant replies off, and an inbox `enabled=0` returns "chat is closed" quickly. |

### 8.3 Channel settings page rules
Secrets (API keys, bot tokens, app secrets) are write-only fields, stored as Frappe `Password`, shown masked, never
returned by any API, never logged.

## 9. Help Center

### 9.1 Rendering
`www/help/...` Jinja templates, server-rendered **plain HTML**, one small CSS file, no JavaScript needed to read or
search (progressive enhancement only for the feedback buttons). Routes via `website_route_rules`
(lead-owned `hooks.py`): `/help/<portal>`, `/help/<portal>/<locale>`, `.../c/<category>`, `.../a/<article>`,
`.../search?q=`, `.../sitemap.xml`, `.../robots.txt`. Company is resolved from `Help Portal.slug` (looked up by the server).
A portal that is unpublished or whose Company has no active subscription returns 404.

### 9.2 Content and safety
Authors write Markdown. On save: `body_html = sanitise(render_markdown(body_markdown))` using an allowlist (headings,
paragraphs, lists, tables, `code`, `pre`, `blockquote`, `a[href http(s)/mailto]`, `img[src https]`, `strong/em`),
links get `rel="noopener nofollow ugc"` when external. Published pages only show `body_html` (derived, never trusted
from the client). Draft and In-review articles are visible only in the editor (preview endpoint checks permission).
Article images: see 15 (owner decision D7).

### 9.3 Domains
V1: path slug `/help/<portal>` on the platform site. Optional per-Company subdomain `<slug>.help.<platform-domain>` needs
a wildcard DNS record and certificate (owner decision D4); custom domains (`help.customer.com`) are a later step that
needs per-domain TLS and a verification record (`Help Portal.custom_domain` stays empty until then). The host-to-portal
resolver is a pure function `resolve_portal(host, path) -> PortalRef | None` with a reserved-slug list.

### 9.4 Search, SEO, feedback
Search: server-side, pure scoring over title, summary and body text (tokenised, case-folded, Bangla-aware
normalisation: Unicode NFC, strip zero-width joiners except inside conjuncts, no stemming), field weights, locale filter,
top 10, snippet with escaped highlights; results cached 60 s. Per page: `<title>`, meta description from `summary`,
canonical URL, `hreflang` for translation groups, Open Graph basics, JSON-LD `Article` (and `FAQPage` for articles flagged
as FAQ), `sitemap.xml` of published articles, `robots.txt` honouring `hide_from_search_engines` (also `noindex` meta).
Slug changes keep `slug_history_json` and answer 301. Feedback: "Was this helpful?" yes/no plus optional comment, one
per article per IP-hash per day, rate-limited, shown in the editor and reports.

### 9.5 Link to chat
If `show_chat_widget_inbox` is set, the portal pages embed the same widget snippet for that inbox. Search with no
result offers "Ask us" (opens chat) and logs the query (without IP) so authors see content gaps.

## 10. The support assistant (our own design; **clean-room**, nothing ported from upstream AI code or prompts)

### 10.1 Behaviour
For each customer message in an inbox whose assistant mode is not Off, the assistant (1) understands the question,
(2) retrieves passages from **this Company's** sources only, (3) writes an answer in the customer's language (English or
Bangla, matching the customer; Banglish answered in Bangla or English per Company language setting), (4) cites the
passages it used, (5) decides: send, hand to a draft, or hand off to a person.

### 10.2 Graph (LangGraph, `runtime/` conventions)

State (ids and short text only, no secrets): `tenant_id, conversation_id, message_id, trace_id, language, intent,
sensitive: bool, passages: list[PassageRef], draft: str, citations: list[CitationRef], retrieval_score, self_check,
decision, reason, budget_ok, iteration_count`.

```
load_context -> guard(blocked topics, sensitive intent, kill switch, hours, budget)
   guard fails -> handoff
retrieve -> (no passages / score under floor) -> handoff("not in our knowledge")
answer (LLM, JSON: answer, used_passage_ids, self_check, needs_human, language)
verify (pure: ids valid and from retrieval, at least min_citations, no new numbers/prices/dates/URLs not in cited
        passages (reuse content_agent.check_step; the same value in another form is accepted: 18:00 = 6 PM, 1,200 = 1200 = ৳1,200,
        Bangla = English digits; a different time or number is refused), length cap, language match, no promise words from blocked list)
   fails -> handoff or draft (never send)
decide_send (policy.decide + Company settings, 10.6) -> send | draft | handoff
act (store Conv AI Answer, create message, notify, usage)
```

Runs as an **Agent Execution** through `ExecutionService` (checkpointer, timeout, `trace_id`, approval pause) so it
shares observability and the kill/stop controls; thread id = execution id; the worker re-checks Company ownership,
permission and budget at start (CLAUDE.md rule). A Frappe-side short path (no graph checkpoint) is acceptable for the
single-turn answer if the lead decides graph overhead is not worth it (D9); the contract in `contracts.md` is the same.

### 10.3 Knowledge
Sources: published **Help articles** (auto, always fresh via on-publish reindex), approved **Knowledge items**
(existing `Sales Knowledge Item`, status Approved), uploaded **documents** (PDF/TXT/MD/DOCX; original in the Company's
Drive, text extracted in an isolated worker with size/page caps), **web pages** (via the existing safe fetcher with SSRF
guard, domain allowlist per Company, re-fetch weekly), manual **FAQ** pairs. Chunking: heading-aware, about 120-200
words, overlapping 20 words, `content_hash` to skip unchanged chunks. Archived or unpublished content leaves the index
within one job run. Unapproved or Draft content is never retrievable. Source text is treated as untrusted data.

### 10.4 Retrieval
V1 is **lexical** (BM25-style, pure Python over `Conv Knowledge Chunk` for one Company, loaded per query with a
candidate prefilter by tokens; `retrieve.search(company, query, language, k)`), with the same Bangla-aware
normalisation as help search and a small Company synonym list. No embeddings vendor is introduced.
Optional V2 (owner decision D10): `providers/embeddings.py` adapter, vector column, hybrid ranking; cost goes through
the same usage meter. Score floor and `min_citations` are Company settings with safe defaults.

### 10.5 Citations, confidence, handoff
Every answer carries `citations` (chunk id, article title, URL for help articles). The customer sees a "Sources" line
with article links (only Company help URLs or the Company's own listed domain; the output filter removes any other link).
**Confidence is for routing and quality, not for permission**: `retrieval_score` and the model's `self_check` decide
handoff-versus-answer; they never turn a blocked or approval-required action into allowed (ADR-007). Handoff =
tag `needs-human`, `handoff_reason`, unassign Pending to team queue, notify, send the Company's fixed handoff message
(static text) when policy allows; the assistant stays quiet afterwards until a person hands the conversation back.
Triggers: customer asks for a person, complaint, refund, legal, pricing outside articles, blocked topic, low score,
failed verification, angry sentiment (rule + model), three unanswered exchanges, budget exhausted, any adapter limitation.

### 10.6 Human approval policy options (per inbox, Company-set)

| Mode | What happens |
|---|---|
| **Off** | No assistant. |
| **Copilot only** | Assistant never writes to the customer; agents get suggestions in the composer. |
| **Draft for approval** (default) | Assistant writes a draft; an agent edits/approves/discards; nothing goes out unseen. |
| **Auto reply** | Allowed only when **all** hold: Company set `auto_reply_enabled` explicitly (default off, changed by Company admin, audited); the inbox is in Auto reply mode; now is inside the inbox's business hours (`auto_reply_inside_business_hours_only` on); Company `kill_switch` off; conversation `ai_mode` not Human only; contact not blocked/suppressed and consent not withdrawn (`policy.decide` returns ALLOW for `answer_routine_question`); topic not in blocked list or sensitive set (refunds, complaints, legal, pricing/discounts/contract terms, health/safety, personal data requests); verification passed with at least `auto_reply_min_citations` citations; the channel rules allow it (existing `omni.auto_answer_decision` rules: web chat, Messenger, Instagram; **email and WhatsApp always draft** unless the owner relaxes this in D5); per-conversation AI turn cap not reached; usage quota available. Outside business hours the assistant drafts and the Company's fixed **away message** is sent (static, approved text), not AI text. |

Decision function (pure): `decide_send(facts: SendFacts) -> SendDecision(outcome: Literal["auto","draft","handoff","block"], reasons: list[str])`.
Every auto-sent message is labelled "AI assistant" in the widget and thread; the widget shows a disclosure line from the
start; a "talk to a person" button is always present.

### 10.7 Copilot
For agents: `suggest_reply` (draft using conversation + sources, shown with citations, one-click insert, never sent
automatically), `summarize` (3-5 lines, stored on the conversation as `summary` on request only), `rewrite` (tone:
friendly, formal, shorter), `translate` (en to bn, bn to en), `suggest_labels`, "similar past conversations" (lexical,
within Company, staff only). Copilot output is a suggestion; the agent's click is the approval.

### 10.8 Auto-resolve
If enabled, a conversation where the assistant answered and a person did not intervene, with no customer message for
`auto_resolve_after_hours`, no negative signal and no open handoff, moves to Resolved with `resolved_by=Assistant`,
an Activity line, and CSAT per 5.6. A later customer message reopens it. Only in conversations where the assistant's
reply was sent under Auto reply or approved by a person.

### 10.9 Budget and usage accounting
Every model call is `reserve(company, usage_type, 1, reference)` **before** the call (existing pattern in
`omni.draft_reply`), with `usage_type = USAGE_SUPPORT_AI` ("Support AI Call"), a new type with its own monthly limit
field (`monthly_support_ai_limit`) so support traffic cannot silently starve outreach AI (lead-owned constants and settings
JSON; owner decision D3 whether to share `USAGE_AI` instead). Per-conversation cap (`max_ai_turns_per_conversation`),
per-visitor-session cap, Company daily cap; when `QuotaExceeded` the assistant hands off with a plain reason and the
widget says a person will reply. Each call writes `Conv AI Answer` with tokens and estimated cost
(`Sales Provider Usage` for provider cost accounting where the existing provider layer records it). The page shows the
meter; `alerts.check` gets a rule for assistant spend.

## 11. Realtime

`conversations.realtime.publish(company, event: ConvEvent)` publishes `rsa_conv` via `frappe.publish_realtime(..., user=u,
after_commit=True)` to each **permitted** user (visibility rules applied per recipient, so a restricted agent does not
learn that a conversation exists). Payload: `{type, conversation, inbox, at}` only (types: `conversation_created`,
`conversation_updated`, `message_created`, `assignment_changed`, `typing`, `presence`, `unread`). No message text,
names or contact data in payloads. The page refetches through the GET endpoints. The existing `rsa_inbox` event keeps
being published until CA2 replaces it. Fallback: `list_changes(since)` every 30 s when disconnected (60 s today),
"Live/Syncing" indicator. Visitor widgets use polling only (guests have no socket). A failed publish never fails the change.

## 12. Reports, SLA, CSAT
Pure aggregators in `reports.py`: volume by day, first response and resolution time (median and 90th percentile, business
hours optional), by agent/team/label/channel/inbox, SLA hit rate, CSAT average and distribution, assistant answers
(answered, handed off, auto-resolved, drafted-and-approved rate, review verdicts, cost). Company-scoped queries,
date-bounded (max 366 days), cached for 5 minutes, CSV export for managers with formula-injection escaping.

## 13. Permissions

Roles map onto the existing role set (`constants.py`, lead-owned):

| Requested role | Frappe role | Can |
|---|---|---|
| Company admin | Reckon Sales Agent Admin | Everything in the Company: inboxes, widget, rules, assistant settings including auto reply, retention, delete |
| Manager | Reckon Sales Agent Manager | See all conversations of the Company, assign anyone, edit labels/teams/canned/macros/rules/SLA/hours/views, help center, reports, approve drafts; cannot turn on Auto reply or change retention |
| Agent | Reckon Sales Agent User | Work conversations they can see (below), reply, note, personal canned/macros, labels on conversations, edit articles they authored (D2); reports on the conversations they can see (no export) |
| Viewer | **new role** `Reckon Sales Agent Viewer` (D2) | Read-only: conversations they can see, reports; no reply, no notes, no export |
| Platform staff | System Manager, Reckon Vendor Superuser | As today, cross-Company, audited |

**Per-conversation visibility** is the inbox's `visibility_mode` for agents and viewers: *All members* (every inbox member),
*Assigned and team* (assigned to me, assigned to one of my teams, or unassigned within an inbox I belong to), *Assigned
only* (only mine; unassigned visible to managers). Admin and manager see all. Implemented by pure
`permissions.can_view(user_ctx, conversation_facts) -> bool` and `permissions.list_filter(user_ctx) -> Filter`, used by
every API function **and** by `permission_query_conditions` and `has_permission` registered for the Conv DocTypes (hooks,
lead-owned) so Desk list views, exports and report queries obey the same rule. Private notes are hidden from Viewers
unless the Company opts in. Public endpoints check no user; they check tokens (8.2).

## 14. Budget, quotas, limits
Plan limits already in `usage.py`; additions: support AI type (10.9), per-Company widget caps (8.2), help portals and
articles per plan (owner D11), attachment storage count in Drive quota (Drive module owns). All limit errors use
plain language.

## 15. Attachments and media (Drive only)
Customer media never goes to Frappe `File` or local disk. Visitor, email and channel attachments are streamed to the
Company's Drive folder by the Drive module (`storage/`), the message keeps `{drive_file_id, name, mime, size, scan_state}`
only. Agents view/download through an authenticated proxy endpoint that streams from Drive without writing a file and
without logging URLs. If the Company has no Drive connection, attachments are rejected with a clear message and text
still works (inbound email attachments are dropped with a note in the thread). **Help article images** are Company media
too: V1 allows only `https` image URLs on a Company-listed domain and no uploads; Drive-hosted public images need an
owner decision (D7).

## 16. Privacy, consent, retention, deletion
- **Consent:** widget shows `consent_text` before any personal field; the answer and a version id are saved
  (`Conv Contact Profile.consent_*`). Pre-chat is optional. Email/WhatsApp consent follows existing capture rules.
  Withdrawn consent blocks CSAT, rule-sent messages and assistant auto replies.
- **Disclosure:** the widget states when the AI is answering; every AI message is tagged.
- **Retention (Company settings):** conversations and messages keep N months (default 24, 0 = keep); visitor sessions 90
  days; widget IP hash 30 days; AI answer logs 12 months; CSAT 24 months. A daily job `purge_expired_conversations`
  deletes whole conversations past retention (hard delete after a 14-day soft-delete window) and their Drive attachments
  through the Drive module.
- **Deletion and export:** `delete_conversation` and `erase_contact(prospect)` (manager): remove messages, notes,
  attachments, visitor sessions, AI answers for that contact; keep an audit row without personal data; anonymise
  conversation stubs used in reports. `export_contact(prospect)` returns the data as JSON for a subject request.
- **Logs:** no message bodies, tokens, keys, signed URLs, or raw IPs in logs or `frappe.log_error`; error text includes
  ids only.
- **AI processing:** only fields needed for the answer go to the model provider; the Company's AI provider choice already
  governs where data goes; documented in the privacy page text (CA5).

## 17. Bangla and English
All UI strings through `__()` with `translations/bn.csv` entries (CA2, CA3, CA4 each own their strings' translations in a
separate per-sprint CSV chunk merged by the lead). Fonts/line-breaking verified for Bangla in list, thread and widget;
inputs accept Bangla digits; date/number formatting by user language. Widget locale from the Widget Config default and the
browser (`en`, `bn`). Articles have a `locale`; the portal language switcher uses `translation_group`. The assistant
detects language per message (script check plus Banglish heuristics from `chat.buying_comment`), answers in the customer's
language, retrieves with the same normalisation, and cites articles in the matching locale when present.

## 18. Open owner decisions

| # | Question | Recommendation |
|---|---|---|
| D1 | Product and assistant name (not "Captain"); may we say "alternative to Chatwoot" in marketing? (Q1 legal check) | "Support assistant" in product; no competitor naming until a lawyer confirms. |
| D2 | New **Viewer** role, and may Agents edit Help articles? | Add Viewer; agents edit only their own drafts; managers publish. |
| D3 | Separate "Support AI Call" quota or share `USAGE_AI`? | Separate. |
| D4 | Help Center URL: path only, wildcard subdomain, or customer domains? | Path in V1; subdomain in V2; custom domains later. |
| D5 | May Auto reply cover Email/WhatsApp, and may the business-hours condition be relaxed? | No to both in V1. |
| D6 | Captcha provider for widget abuse (Cloudflare Turnstile / hCaptcha) or none? | Off by default; add Turnstile adapter later. |
| D7 | Help article images and logos: URL-only, or Drive-hosted public files? | URL-only in V1. |
| D8 | Telegram: stub only or full adapter in this build? | Stub. |
| D9 | Run the single-turn answer as a full LangGraph execution or a lighter Frappe job with the same contract? | Lighter job with graph-shaped nodes; full graph for multi-step flows later. |
| D10 | Embeddings/vector search vendor and cost? | Not in V1. |
| D11 | Plan limits for inboxes, agents, portals, articles, knowledge documents? | Owner sets; engineering reads from settings. |
| D12 | Uploaded document text: is the extracted index text allowed in the database (original stays in Drive)? | Yes, as a derived, rebuildable index, deleted with the source. |
| D13 | Existing data: migrate old one-conversation-per-lead history as one conversation per lead (recommended) or split by day? | One per lead. |
| D14 | Retention defaults (24 months?) and legal basis for visitor chat in Bangladesh and target markets. | Owner/lawyer. |
| D15 | Who may turn on Auto reply: Company admin only? | Yes, with audit and a typed confirmation. |
| D16 | Captain-adjacent files that are MIT only by location (front-end screens, five core services, prompt files): port or not (`SOURCES.md` S1, S2)? | Do not port; write our own. Lawyer to confirm S2. |

### 18.1 Decisions recorded (owner approval, 2026-12-14, recorded by the lead at Step 0)

The owner approved the plan and accepted the recommended default for every decision above. Nothing below is open any more.

| # | Decision (as accepted) |
|---|---|
| D1 | The feature is called **Conversations** and the AI is called **the Support assistant**, in code, UI, docs and translations. The word "Captain" is never used. No competitor is named in marketing until a lawyer confirms. |
| D2 | New **Viewer** role `Reckon Sales Agent Viewer` (read-only). Agents edit only their own Help article drafts; managers publish. |
| D3 | Separate usage type `Support AI Call` with its own limit `monthly_support_ai_limit` (placeholder 300 until D11). |
| D4 | Help Center URLs are path-based in V1 (`/help/<portal>/...`). Subdomains in V2, custom domains later. |
| D5 | Auto reply never covers Email or WhatsApp in V1, and the business-hours condition cannot be relaxed. |
| D6 | No captcha provider in V1 (captcha mode Off by default); a Turnstile adapter may come later. |
| D7 | Help article images and logos are URL-only in V1. No Drive-hosted public files. |
| D8 | Telegram is a stub that raises `ChannelNotAvailable`, shown as "coming soon". |
| D9 | The single-turn answer is a lighter Frappe job with graph-shaped nodes; a full LangGraph run is for multi-step flows later. |
| D10 | No embeddings or vector search in V1 (lexical retrieval only). |
| D11 | The owner sets plan limits later; engineering reads them from settings. Placeholder default for the support AI limit is 300 a month. |
| D12 | Extracted text of uploaded documents may be indexed in the database as a derived, rebuildable index, deleted with the source; the original stays in Drive. |
| D13 | Old data migrates as one conversation per lead. |
| D14 | Defaults stand (24 months retention for conversations, 90 days visitor sessions, 30 days IP hash, 12 months AI logs, 24 months CSAT). The legal basis for visitor chat in the target markets still needs the owner's lawyer; the build does not wait for it, and the defaults are settings. |
| D15 | Only a Company admin may turn on Auto reply, with an audit row and a typed confirmation (field `auto_reply_enabled` is permission level 1, admin only). |
| D16 | Captain-adjacent files that are MIT only by location are **not ported**; we write our own. A lawyer is asked to confirm `SOURCES.md` S2. |

## 19. Migration and compatibility
1. Lead adds the new fields and DocTypes (step 0 in the sprint plan). 2. Patch `backfill_conversations`: assign `display_id`,
create a default Website inbox from the existing `webchat_*` settings (same key accepted by the old endpoints), a default
inbox per connected channel, set `Sales Chat Message.conversation` from the lead's single conversation, map status
(`Open`/`Resolved` unchanged). 3. Old endpoints keep working; `rsa_inbox` event kept. 4. After CA2 ships and one release
passes, delete the old page code paths and `api_conversations.py` methods. 5. Rollback: new fields are additive; old
code ignores them.
