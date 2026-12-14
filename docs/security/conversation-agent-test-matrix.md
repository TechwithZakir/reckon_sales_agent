# Conversation Agent: security and operations test matrix (CA5)

Companion to `docs/security/test-matrix.md`. Every row names the test file, what it proves, and its result on the
in-memory fakes. **Nothing here has run on a bench or in a browser**: the tests use the fake site in
`tests/conv_ca1_support.py`, `conv_widget_fakes.py` and the two-Company world in `tests/conv_world.py`. The bench-only
checks are in `docs/conversation-agent/acceptance-checklist.md`.

Run: `python -m unittest discover -s tests -v` (venv with `requests beautifulsoup4 lxml ruff pydantic langgraph anthropic`).
A known defect is an `expectedFailure` test (decorator `known_finding("F-CA5-nn", ...)`); when it is fixed the test
reports an "unexpected success": delete the decorator and move the finding to the closed list below.

## 1. Tests

| ID | Area (sprint-plan criterion) | File | What it proves | Result |
|---|---|---|---|---|
| ISO-1..2 | Isolation (1) | `test_conv_isolation_matrix.py` | AST inventory of every whitelisted function in `api_v1_conversations*.py` and `api_help_public.py` (over 120): none takes a company, each resolves it on the server, guest endpoints are exactly the reviewed 14; every Conversation DocType has a required Company link and is in the tenant hooks | pass |
| ISO-3..6 | Isolation (1) | same | Two Companies x four roles x three visibility modes x four kinds of conversation: an oracle written from design section 13 agrees with `permissions.can_view` and the list query; cross-Company calls (get, reply, note, assign, erase, export) refuse with the same error as a missing record; settings records (labels, teams, canned replies) are Company-owned | pass |
| ISO-7..9 | Isolation (1) | same | Realtime events reach only the right Company and only people who may see the conversation; widget keys, tokens, help slugs and CSAT tokens never cross Companies; assistant retrieval filters by Company | pass |
| ABU-1 | Widget abuse (2) | `test_conv_widget_abuse_e2e.py` | Forged, truncated, expired, revoked and replayed tokens get one answer and store nothing | pass; F-CA5-02 |
| ABU-2 | same | same | Origin spoof from a non-browser client changes nothing the server relies on (frame-ancestors is a browser control; the token is the credential) | pass |
| ABU-3 | same | same | Flood and spam: caps per address, session and Company; the limit clears when the window passes; spam score, honeypot, link stuffing | pass |
| ABU-4..5 | same | same | Oversize bodies, malformed JSON, arrays, wrong content type, header injection, control characters: plain 4xx, no traceback | pass; F-CA5-01, F-CA5-03 |
| ABU-6..8 | same | same | Key enumeration answers uniformly; attachment attacks (type, size, name, double extension, count, other session's ticket); no answer leaks a Company, key or internal id | pass |
| XSS-1..7 | XSS (3) | `test_conv_xss.py` | A corpus of 60+ payloads through messages, notes, contact names, labels, canned replies, article titles and bodies, email HTML, AI output, attribute values, CSV export and the Desk builders (real CA2 builders run in Node) | pass; F-CA5-04 |
| RAT-1 | Rate limits (4) | `test_conv_rate_limits.py` | Every `allow_guest` function has a Frappe `rate_limit` with real numbers and one method; the list of guest endpoints is exactly the reviewed one | pass |
| RAT-2..3 | same | same | Every request kind is stopped by its IP cap; session and Company caps; window reset; unknown kind refused; a Company can lower but never raise the address cap | pass |
| RAT-4 | same | same | The 429 sentence and shape are the same on every endpoint; a missing or wrong API key gets one 401 body | pass; F-CA5-06 |
| FI-1 | Failure injection (5) | `test_conv_failure_injection.py` | Channel down: message stays, plain error, retry sends once; an adapter that raises leaks no secret | pass |
| FI-2 | same | same | Double send: the job twice, the enqueue key, approve twice, retry after success, a private note | pass |
| FI-3 | same | same | LLM timeout or error: hand-over, no text to the customer, the inbound message is never lost | pass |
| FI-4 | same | same | Drive unavailable: erase still removes the data and reports files pending | pass |
| FI-5 | same | same | Realtime or Redis down: the change still succeeds, polling still sees it, counters fail open | pass |
| FI-6 | same | same | Worker killed before the send: one send on rerun. Killed after the send: duplicate | **F-CA5-05** |
| FI-7..8 | same | same | Duplicate webhooks (20 times, two Companies, insert race); lock timeout before store; failed auto-assign keeps the message; two claims of one conversation | pass |
| POL-1..6 | Policy (6) | same | Only `send_reply`, `queue_assistant_reply`, `send_template`, `approve_draft`, `retry_delivery` can queue a message, and the automatic ones obey `policy.decide`; suppressed, withdrawn, kill switch and channel rules all stop it, also after queueing; a Manager cannot enable auto reply; an Admin must type `AUTO REPLY`; every enablement is audited | pass |
| PRV-1 | Privacy (7) | `test_conv_privacy.py` | Consent: the pre-chat tick is required when the Company asks for it; consent is saved with time and wording version | **F-CA5-07, F-CA5-08** |
| PRV-2 | same | same | Erase removes messages, notes, surveys, read states, AI answers, sessions and Drive files of one contact in one Company; the audit row holds counts only; twice is safe; only an Admin/Manager can erase | pass |
| PRV-3 | same | same | Export holds messages, profile and ratings, no secrets, only that Company's data, is audited | pass; **F-CA5-09** |
| PRV-4 | same | same | Retention: a quiet run changes nothing, soft delete, 14 days grace, hard delete with Drive hand-over, per-Company months, 0 keeps everything, AI and survey periods, one Company failing does not stop the rest | pass; **F-CA5-10** |
| PRV-5 | same | same | No log call names a body, token, address or email (AST); a failing intake and send write nothing personal | pass |
| SRC-1..5 | Sources (9) | `test_conv_sources_guard.py` | Port log vs headers, nothing from `enterprise/`, no Chatwoot or Captain wording in anything shipped, notices in place, secret scan clean on conversation files | pass (guard checked with planted violations) |
| OBS-1..4 | Observability (8) | `test_conv_observability.py` | Pure summaries, nine alert rules (fire on a bad day, quiet on a good one, small samples ignored), per-Company snapshot with no text, alert delivery once and in plain words | pass; **F-CA5-11**; 2 skips until the lead wires the alert line and the runbook is read |
| LOAD-1 | Operations | `test_conv_load_script.py` | The load script refuses production, needs the acknowledgement, stays under the widget's own limits, stops on errors or on a 429 | pass |
| E2E | Browser (static) | `e2e/tests/conv_widget.spec.js`, `conv_help.spec.js` | Widget and Help Center against staging with two Companies; **not run** (no bench, no browser here); syntax checked with `node --check` | not run |

Count on the fakes: 287 tests in the nine files above, 11 of them expected failures that document a real defect.

## 2. Findings (open)

Severity is the author's judgement. Each row has a failing test; the "Fix" column is the exact change proposed. None of
these was fixed in CA5 (test and docs sprint).

| ID | Severity | Area | Where | Fix | Suggested owner |
|---|---|---|---|---|---|
| F-CA5-05 | **Medium** | Sending | `conversations/messages.py:481` `deliver` | A worker killed between the channel call and the `Sent` write leaves the row `Queued`; the rerun sends again (duplicate WhatsApp or email). Before the adapter call set `delivery_status="Sending"` with a timestamp; after, `Sent`. A rerun that finds `Sending` older than 5 minutes marks it `Failed` with "We could not confirm this message was sent. Check the channel before sending it again." Pass `idempotency_key=message` to adapters that support it | CA1 owner |
| F-CA5-07 | **Medium** | Privacy | `conversations/intake.py:55` `receive_message`, `attributes.py:89` | `web.build_inbound` sets `meta.consent_given` and `consent_text_version`; nothing reads them, so `consent_state` stays `Unknown` and `consent_at` and `consent_text_version` stay empty. Add `attributes.record_consent(company, prospect, state, version, actor)`; call it as another `_safe` step in intake; audit `consent_given` | CA1 + CA3 |
| F-CA5-08 | **Medium** | Privacy | `attributes.py` | Nothing sets consent to `Withdrawn` (only a hand edit in Desk, unaudited). The same `record_consent`, a Desk button and an inbound STOP / UNSUBSCRIBE keyword | CA1 |
| F-CA5-09 | Low-Medium | Privacy | `service.py:909` `export_contact` | Returns `"notes": []` always and omits AI answers and the visitor session although erase removes all three. Fill `notes`, add `ai_answers` and `sessions` (never IP hash or token), or list them under `excluded` | CA1 |
| F-CA5-10 | Low | Operations | `retention.py:25` | No dry run: the first run hides and deletes. Add `preview_expired(company=None, now=None)` returning counts (same filters, `frappe.db.count`) and show it on the settings page | CA1 |
| F-CA5-11 | Low | Observability | `widget/store.py:199` `frappe_services` | `Services.on_rate_limited` is never set, so refused requests are not counted and `conv_widget_flood` cannot fire. Pass `on_rate_limited=` a function that calls `observability.conversations.record_rate_limited(kind, inbox)` | CA3 |
| F-CA5-01 | Low-Medium | Widget | `channels/web.py:32` `CLIENT_ID` | `$` matches before a trailing newline, so `"abc12345\n"` is a different id from `"abc12345"` and a replay is stored twice. Use `re.fullmatch` (or `\Z`) | CA3 |
| F-CA5-02 | Low | Widget | `widget/session.py:60` `_unb64` | Non-strict base64: `token + "\n"` or `"!!"` still verifies, so tokens are non-canonical. Reject any character outside `[A-Za-z0-9_-]` before decoding | CA3 |
| F-CA5-03 | Low | Widget | `channels/web.py:33` `EMAIL` | Transcript address check accepts `< > , ; "`. Tighten the local part and use `fullmatch`; a transcript is sent to the address typed | CA3 |
| F-CA5-04 | Low | Widget | `widget/config.py:54` `_link` | The consent link accepts `http://` though the message says https. Require `https://` | CA3 |
| F-CA5-06 | Low | Widget | `widget/service.py:169` `open_session` | A made-up key is answered 404 before any layered limit counts it (only Frappe's 240/min decorator applies) and, once limited, a real key answers 429 while a made-up one answers 404. Keys are 24 random characters and public in the embed, so the risk is low. Count a `preauth` hit before the key lookup | CA3 |

## 3. Observations (read from the code, no failing test)

- `api_v1_conversations_inboxes.py` has no `rate_limit` decorator on its authenticated endpoints, and several read endpoints (`get_inbox`, `get_widget_config`, `embed_snippet`, `channel_health`, `list_inboxes`) are guarded by company ownership only, not by a manager role. Probably intended (agents need the list); confirm with the owner.
- `widget/abuse.FrappeCounters.hit` returns 0 (fails open) when Redis is down: no per-visitor limit until it is back. The decision is documented in the code; the runbook says what to do.
- The CSAT survey message is queued as an Assistant/Rule-style automatic message but its `sender_type` is set to `System`, so the delivery-time kill-switch recheck does not apply to it. It is a one-line survey link, but confirm that is intended.
- `assistant/usage.get_support_llm` uses a fake model when the site config key `rsa_support_fake_llm` is set. Make sure that key can never be set on production (add it to the release checklist).

## 4. Not verified without a bench

Real MariaDB row locks and deadlocks (the fake `get_value` ignores `for_update`), RQ job de-duplication and worker kill,
Redis behaviour, real HTTP headers (`Content-Security-Policy`, `Retry-After`) from the Frappe stack, browsers (CSP, iframe
sandbox, `postMessage`), Google Drive trash calls, real channel providers, the scheduler running the retention and alert
jobs, and the Frappe Desk list pages. Each has a step in the acceptance checklist.
