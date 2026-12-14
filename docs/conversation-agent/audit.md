# Conversation Agent: what the repository already has (Sprint CA0 audit)

Audited at `main` = `4e68032`, on 2026-12-14. Read-only: no code changed. Status: **done**, **partial**, **missing**.

## 1. What exists today

| Piece | File | What it does |
|---|---|---|
| Conversation record | `doctype/sales_conversation` | **One per lead** (`company` + `prospect`). Fields: `title`, `status` (Open/Resolved), `assigned_to` (User), `ai_mode` (Company default / Autopilot / Suggest only / Human only), `last_channel`, `last_inbound_at`, `handoff_reason`, `resolved_on`. Tags use Frappe's own tags. |
| Message record | `doctype/sales_chat_message` | Channel (Messenger, Instagram, Web Chat, SMS, Voice, WhatsApp, Email), direction In/Out, kind (Message/Comment), `contact_id`, `account_id`, `external_id` (idempotency), `text` (plain Small Text), link to the outreach message. **No attachments, no private notes, no sender user, no delivery status.** |
| Desk logic | `agents/conversations.py` | Pure `effective_mode`, `pick_agent` (fewest open), `parse_agents`; `touch_inbound` (re-open, auto-assign, notify), `handoff` (tag `needs-human`), tags, `agents_for`. |
| Chat intake | `agents/chat.py` | Meta signature check, webhook parsers, `receive_chat` (store, lead create/match, event, notify), `deliver` (Meta send, 24-hour window), `auto_draft`, `remind_waiting` (every 5 min), response stats, `origin_allowed`, `visitor_fields`. |
| Reply drafting | `agents/omni.py` | `timeline`, `threads`, `choose_channel`, `draft_reply` (LLM draft saved as `Sales Outreach Message`, content check, `auto_answer_decision`), `compose`, `reply_channels`. |
| Email | `agents/email_threads.py` | `Communication.after_insert` files mail to the lead thread; AI draft; approval. Lead found only via `CRM Lead` reference. |
| Realtime | `agents/inbox_events.py` | `notify_inbox` publishes `rsa_inbox` per team member after commit; page keeps a slow poll fallback. |
| Public chat API | `api_channels.webchat_messages` (GET), `webchat_send` (POST), guest, `rate_limit` (120/min, 20 per 5 min) | Company found by `webchat_key` in `Sales Agent Settings`; Origin allowlist (`origin_allowed`; **empty list = any website**); `text/plain` JSON to avoid pre-flight; CORS echo of the exact Origin, no cookies. Visitor id is client-chosen (regex-checked). |
| Widget | `public/js/reckon_webchat.js` | Shadow-DOM bubble, text only, `localStorage` visitor id, polling. Embedded as a `<script data-key=...>`. **`www/f.html` and `www/l.html` are not chat**: `/f/<slug>` redirects to a signup form, `/l/<code>` is the campaign link tracker. |
| Desk API | `api_conversations.py` | `threads`, `thread`, `assign`, `set_status`, `set_mode`, `tag`, `send`, `suggest`, `approve_and_send`, `discard`, `block`, `delete_chat`, `copilot_summary`, `copilot_book_meeting`, `copilot_add_task`, `dock_access`. Old style (`@frappe.whitelist`, not `api_v1_*`). |
| Channel set-up API | `api_channels.py` | Meta webhook, social connect/callback, `overview`, `set_webchat`, `set_fast_answers`, per-account switches, WhatsApp sign-up, guides. |
| Page | `page/sales_inbox/` (302 lines JS) | Desk page `/desk/sales-inbox` "Conversations". Left list with filters waiting/mine/unassigned/needs-a-person/open/resolved, search, thread, right context dock, dock layout controls, sound, Live/Syncing indicator. Keyed by **prospect**, not by conversation. |
| Approval policy | `agents/policy.py`, `agents/approvals.py`, `omni.auto_answer_decision` | Contact actions blocked by suppression, consent, kill switch; fast-answer rules (see `docs/channels.md`). |
| AI plumbing | `providers/llm.py`, `usage.py` (`reserve`, `USAGE_AI`), `agents/content_agent.approved_knowledge`, `doctype/sales_knowledge_item` | LLM `complete_json`; monthly AI quota; **approved Knowledge items** (title, category, status, language, content, approval). |
| Runtime | `runtime/` (LangGraph graph, nodes, checkpointer, approvals) | Used for agent runs; conversation replies do **not** go through it today. |
| Tests | `tests/test_conversation_desk.py`, `test_conversations_autopilot.py`, `test_channels.py` | Pure-function and wiring tests. |

Note: the page is registered as `sales-inbox` (`constants.INBOX_PAGE`), shown under the Sales Agent workspace as
`/desk/sales-agent/sales-inbox`. CA2 rebuilds this same page in place; its route stays. Sidebar and `constants.py`
registration are lead-owned (see `sprint-plan.md`).

## 2. Feature gap table

| # | Feature | Status | What exists / what is missing |
|---|---|---|---|
| 1 | Conversations list, Mine / Unassigned / All tabs | **partial** | Filters "mine", "unassigned", "open", "resolved" exist client-side over a `threads()` call capped at 40 and keyed by lead. No server-side paging, no "All" with counts, no per-agent counts. |
| 2 | Many conversations per contact | **missing** | Model is one conversation per lead for ever. Needed: a new conversation after resolve, per channel/inbox. |
| 3 | Statuses | **partial** | Open, Resolved only. Missing Pending and Snoozed (with wake-up job). |
| 4 | Priority | **missing** | |
| 5 | Filters and saved folders | **partial** | Fixed filter buttons and search; no combined filters, no saved views. |
| 6 | Labels | **partial** | Frappe tags on the conversation (`add_tag`, `needs-human`). No Label master (colour, description), no label filter, no contact labels. |
| 7 | Teams | **missing** | `chat_agents` is a text list in settings. No Team, no team assignment. |
| 8 | Multiple human agents | **partial** | `agents_for` lists users; `pick_agent` is fewest-open. No inbox membership, no availability, no capacity. |
| 9 | Assignment | **partial** | Manual `assign`, auto-assign with lead owner stickiness. No round-robin option, no team, no unassign rules, no audit of who assigned. |
| 10 | Agent availability (online/busy/offline) | **missing** | |
| 11 | Private notes | **missing** | No note type in `Sales Chat Message`. |
| 12 | Canned responses | **missing** | `Sales Message Template` is for campaigns/WhatsApp templates, not inline quick replies. |
| 13 | Macros | **missing** | |
| 14 | Automation rules on conversations | **partial** | `automation/engine.py` handles lead/deal journeys, not conversation events. |
| 15 | Custom attributes (contact, conversation) | **missing** | |
| 16 | Contact panel | **partial** | Right dock shows lead context and copilot summary. No editable attributes, no notes list, no "previous conversations" list, no merge from the panel (Data Quality merge exists elsewhere). |
| 17 | Contact link to CRM | **done** | `Sales Prospect` linked to CRM Lead; tenancy rules in `crm_tenancy.py`. Kept as the contact store. |
| 18 | Website chat widget | **partial** | Text-only bubble, polling, no attachments, no pre-chat form, no business hours, no CSAT, no colour/position/locale settings, one fixed key per Company (no multiple widgets), visitor id chosen by client, empty origin list means any origin, no signed session. |
| 19 | Widget settings page | **partial** | Title, welcome, key, origins, enabled on `sales-channels`; no live preview, no snippet builder beyond key. |
| 20 | Email channel | **partial** | Inbound via CRM-linked `Communication` only; mail from unknown senders is dropped (`_lead` returns None); no subject-based threading, no shared support mailbox inbox. |
| 21 | WhatsApp | **partial** | Inbound/outbound via existing providers and 24-hour rule (`providers/channels.py`, `handle_whatsapp`). Not in the conversation model as an inbox; no template picker per conversation beyond `_wa_templates`. |
| 22 | Facebook Messenger, Instagram | **done** (messages) / **partial** (inbox config) | Webhook, signature check, send, comment-to-chat. Connected accounts are `Sales Social Account`, not selectable inboxes. |
| 23 | Telegram | **missing** | |
| 24 | Public API channel | **missing** | `api_public.py` / v1 webhooks exist for other purposes; no message-in/webhook-out inbox API. |
| 25 | SMS and Voice rows | **partial** | Channel values exist (`Twilio`, `telephony.py`); treated as lead timeline, not live chat. Out of scope for this build. |
| 26 | Attachments (images, files) | **missing** | And Drive-only rule for customer media applies (see `design.md` section 15). |
| 27 | Business hours | **missing** | Policy has quiet hours for campaigns only. |
| 28 | SLA (first response, resolution) | **partial** | `remind_waiting` after N minutes and `response_stats` median. No policy, targets, breach flags. |
| 29 | CSAT | **missing** | |
| 30 | Notifications | **partial** | Notification Log on assignment/handoff, realtime event, reminder cron. No per-user preferences, mentions, email digest. |
| 31 | Mentions in notes | **missing** | |
| 32 | Realtime updates | **done** | `rsa_inbox` per user plus poll fallback. Payload carries only prospect; will carry conversation id. |
| 33 | Reports | **partial** | Median response time per week only. Missing volume, resolution time, per-agent, per-label, CSAT, SLA. |
| 34 | Help Center portal, categories, articles | **missing** | `www/` has only privacy and terms pages. |
| 35 | Help Center search, feedback, SEO | **missing** | |
| 36 | AI reply drafting | **done** | `omni.draft_reply`, approval, fast-answer policy. |
| 37 | AI answers from the Company's knowledge | **partial** | Uses all approved Knowledge items as prompt text (no retrieval, no citations, no confidence, no document import). |
| 38 | AI handoff to human | **done** | `conversations.handoff` with reason and tag. |
| 39 | Copilot for agents | **partial** | `copilot_summary`, book meeting, add task. No suggested reply panel with sources, no tone/translate helpers. |
| 40 | AI auto-resolve | **missing** | |
| 41 | AI usage accounting | **done** | `reserve(company, USAGE_AI)` per call; no separate meter for support answers or per-source cost. |
| 42 | Tenant isolation | **done** (Company-scoped doctypes) / **partial** (public widget key lookup, per-conversation visibility) | |
| 43 | Per-conversation visibility (agent sees only own / team / inbox) | **missing** | Role permission is Company-wide today. |
| 44 | Bangla and English | **partial** | AI replies match language; `chat.py` buying-comment words include Bangla; UI strings use `__()` with Bangla translations for existing page. New UI needs Bangla throughout; KB articles need language per article. |
| 45 | Privacy: consent, retention, deletion | **partial** | `delete_chat` and `block` exist; `capture_notice.py` for forms. No widget consent text, no retention schedule for conversations, no visitor data export. |
| 46 | Abuse controls on widget | **partial** | Rate limits per IP via Frappe limiter; no per-visitor/per-Company caps, no spam score, no honeypot, no block list for visitors. |

## 3. Risks found in the current code (carry into the design)

1. **Public widget trusts the browser for visitor identity.** The visitor id is a client-held string; anybody who learns
   it can read that visitor's thread. Replace with signed session tokens (design section 8).
2. **Empty origin allowlist means every website is allowed.** Make "no origin listed" mean "widget off", with a clear
   warning in the settings page.
3. **`frappe.set_user("Administrator")` in `webchat_send`.** Works, but a public call running as Administrator is a
   hazard; replace with a narrow service function that never changes the session user.
4. **`api_conversations.thread(prospect)` is keyed by lead name from the browser.** It must keep checking the lead's
   Company on the server; the new API keys on conversation id and checks Company and visibility.
5. **`threads()` is capped at 40 and filtered client-side.** Cannot scale; new list endpoint is server paged.
6. **Pending drafts live in `Sales Outreach Message`** (campaign table) with `is_reply`. Keep for outbound approval
   (it is the policy boundary), but link it to the new conversation and message.
7. **Channel "Web Chat" visitor details are unverified** (`_prospect_for` already refuses to merge on them). Keep.
