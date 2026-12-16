# Conversation Agent: CA5 sign-off (re-audit of main after CA1 to CA8)

Date: 2026-12-15. Scope: the Conversations module as on `main` at commit `db7537a` plus the commit that adds this file.
Method: tests on the in-memory fake Frappe (`tests/conv_world.py`), source review, static (AST) inventories. **Nothing in this
report was run on a real bench or in a browser.** Read it with section 5 ("Not verified").

Verdict: **safe to run on the sandbox with real Companies in test mode. Not signed off for production** until the items in
section 5 are done by a person on the bench (bench migrate and smoke, a real-browser pass, Redis and worker-kill behaviour).

## 1. Result of the original findings (first sign-off, commit 0a59704)

| Id | Severity | What | Fixed in | Test now |
|---|---|---|---|---|
| F-CA5-01 | Low-Med | Widget client id accepted a trailing newline (`$`) | e21653a (CA3) | `test_conv_widget_abuse_e2e` (was xfail) |
| F-CA5-02 | Low | Non-strict base64 token accepted | e21653a (CA3) | `test_conv_widget_abuse_e2e` |
| F-CA5-03 | Low | Email pattern let odd addresses through | e21653a (CA3) | `test_conv_xss` |
| F-CA5-04 | Low | Consent link could be plain http | e21653a (CA3) | `test_conv_xss` |
| F-CA5-05 | Medium | Worker killed after a send could send twice | e5ceb11 (CA1: a Sending marker before the channel call) | `test_conv_failure_injection` |
| F-CA5-06 | Low | Made-up widget key answered 404 before the per-address limit | 2edced1 (CA3) | `test_conv_rate_limits` (confirmed: the key now counts against the open limit) |
| F-CA5-07 | Medium | Consent never saved | e5ceb11 (CA1) | `test_conv_privacy` |
| F-CA5-08 | Medium | No way to set consent Withdrawn or Given (STOP did nothing) | e5ceb11 (CA1) | `test_conv_privacy` |
| F-CA5-09 | Low-Med | Contact export left out notes, AI answers, session | e5ceb11 (CA1) | `test_conv_privacy` |
| F-CA5-10 | Low | Retention had no dry run | e5ceb11 (CA1) | `test_conv_privacy` |
| F-CA5-11 | Low | Rate-limit counter hook never set | e21653a (CA3) | `test_conv_observability` |

All eleven are **done**. The expected-failure markers were removed by the owning sessions; the nine CA5 files run clean.

## 2. New findings in this re-audit

| Id | Severity | Where | What | Status |
|---|---|---|---|---|
| F-CA5-12 | Medium (needs an app registering a skill) | `conversations/assistant/data_registry.py` `extension_skills()` | A data skill registered through the `sales_agent_data_skills` hook was **not checked** when loaded. A skill with a field named `valuation_rate` or `api_key`, or a row cap of 500, was readable by the assistant: with no allowed-fields list saved, `effective_fields` returns every field of the entry. Only a unit test (`registry_problems`) noticed, and only for skills that existed in the test run. | **Fixed** in the CA5 commit: `data_guard.skill_problems(spec)` is now run at load; a failing skill is logged and skipped. Tests: `test_conv_ca5_recheck.ExtensionSkillsAreChecked`. |
| O-1 | Low | `api_v1_conversations_messages.download_attachment` (CA1, uncommitted when read) | Reviewed: Company, conversation and the private-note rule (Viewer) are checked; blocked scan state is refused. `tests/test_conv_api_v1.Wiring` (2 tests) fails on it because a download does not go through `respond()` and is a GET with a file response. | **Open, CA1.** Fix: add `download_attachment` to the two allow-lists in `test_conv_api_v1` (a file download cannot return `{ok, data}`), or the owning session says otherwise. Hardening to add at the same time: set `X-Content-Type-Options: nosniff` and serve the stored mime, not a guess from the file name. |
| O-2 | Low | `FrappeCounters` (rate limits) | Fail-open when Redis is down (a visitor is not locked out, but the per-address limit is gone for that time). Same as the first audit. | Accepted, written in the runbook. |
| O-3 | Low | CSAT survey send | Skips the kill-switch re-check that the other outbound paths do. Same as the first audit. | Open, CA1 (small). |
| O-4 | Info | `rsa_support_fake_llm` site-config key | If set on a production site the assistant answers from the fake model. | **Done (2026-12-16):** `scripts/prod_config_check.py` fails on any site-config key with "fake" in its name that is switched on; `scripts/smoke_test.py --site-config FILE` runs it; the runbook says when. |
| O-5 | Info | Catalogue data skills (owner `company`) | An anonymous visitor may read a catalogue skill. Safe only when the DocType holds nothing per customer. The shipped registry has none; an extension author must know. | Documented in `docs/conversation-agent/data-skills.md` by CA8; the load check now also refuses a skill without a Company field. |

## 3. Checklist you asked for

| Area | Result | Where |
|---|---|---|
| Tenant isolation matrix, all Conversations DocTypes and APIs | **Done, pass.** Every whitelisted function is inventoried (guest, role, method, rate limit); two Companies, four roles, three visibility modes. The new `telegram_webhook`, held-message list/review and data-skill APIs are in the inventories and take no Company from the browser. | `test_conv_isolation_matrix`, `test_conv_ca5_recheck` |
| Permission and role tests (Viewer) | **Done, pass.** Viewer cannot write, reply, assign, see private notes or the held-message queue. | `test_conv_isolation_matrix`, `test_conv_permissions` |
| Privacy and consent | **Done, pass** after the CA1 fixes (consent record, STOP, export, retention dry run, erase). | `test_conv_privacy` |
| Rate limits (F-CA5-06) | **Confirmed fixed** (2edced1). Every guest endpoint has a layered limit. | `test_conv_rate_limits` |
| Prompt injection and untrusted content, Support assistant | **Done, pass.** Customer text, help sources and catalogue rows are neutralised before the model; the answer check refuses unsupported answers; a model pick of an unknown skill, a Company or a filter is refused (`extra="forbid"`). A catalogue row cannot break out of the data block. | `test_conv_xss`, `test_conv_assistant_eval`, `test_conv_dataskills_*`, `test_conv_ca5_recheck` |
| SSRF and outbound inventory | **Done, pass.** `providers/captcha.py` (fixed Cloudflare host, no redirects, 8 s timeout) and `providers/telegram.py` are on the reviewed list; every outbound call has a timeout. | `test_security_ssrf_outbound` |
| Widget key abuse | **Done, pass.** Unknown, disabled, other-Company and wrong-origin keys, token replay across keys, client id tricks, honeypot, attachment abuse. | `test_conv_widget_abuse_e2e` |
| Spam queue | **Done, pass.** Held messages are manager-only, Company-bound (another Company's session answers "not found"), approve is idempotent, dismiss deletes, queue capped at 20, the visitor sees nothing different. A held message is stored as typed, so the screen must escape it (static check that no held text goes through `innerHTML`). | `test_conv_widget_review`, `test_conv_ca5_recheck.SpamQueueAccess` |
| Turnstile (692f1db) | **Done, pass.** Fails closed (any error, a non-literal `true`, a redirect, a 500); the secret is never logged, echoed or in the guest config; a solved challenge releases only a *suspicious* message, never a hard-blocked one and never a later spam message from the same session. | `test_conv_ca5_recheck.TurnstileCannotLiftAHardBlock`, `TurnstileVerifierIsTight` |
| Telegram webhook | **Done, pass.** Unknown inbox, other channel, switched-off inbox and wrong secret get one identical denial; the secret is compared in constant time; an empty secret never matches an empty header. | `test_conv_ca5_recheck.TelegramWebhookIsOneDoor`, `test_conv_channels` |
| Data skills (CA8) | **Done, pass** after F-CA5-12. | `test_conv_dataskills_*`, `test_conv_ca5_recheck` |
| Observability, runbook, acceptance checklist, load script | Done in 0a59704; alert registration is wired in `observability/alerts.py`. | `test_conv_observability`, `docs/runbooks/conversation-agent.md` |
| **Real-browser QA of all Conversations pages on erpdev.reckon.tech** | **NOT DONE.** The sandbox showed its sign-in page. Signing in is the owner's, so I stopped. | section 5 |

## 4. Test state at sign-off

* `python -m unittest` over the nine CA5 files plus `test_conv_ca5_recheck`: OK, 1 skip (an attribute value cleaner that the test
  looks for by name and that does not exist; kept so the test starts working when it does).
* `ruff check .`: clean at the time of the run.
* Full suite before the CA5 commit: only failures were the 3 Gemini adapter errors (the `google-genai` package is not in my venv) and the
  2 `test_conv_api_v1` wiring tests for `download_attachment` (O-1, CA1's uncommitted work).
* The Telegram constant `SECRET_HEADER` was renamed `TELEGRAM_AUTH_HEADER` (it is a header *name*; the old name tripped the secret
  scanner in `test_release_engineering` and `test_conv_sources_guard`). The rename reached `main` inside another session's commit.

## 5. Not verified, and who must do it

1. **Real-browser QA** of Sales Inbox, Conversation settings, Conversation reports, Customer records, Chat and channels, Help
   centre pages, the website widget: owner signs in to `erpdev.reckon.tech`, then a session can run `e2e/tests/conv_widget.spec.js`
   and `conv_help.spec.js` (written, `node --check` clean, never run) and walk `docs/conversation-agent/acceptance-checklist.md`.
2. **Bench job**: install, migrate, smoke test run only on GitHub CI. Read it after every push.
3. Real MariaDB row locks, RQ de-duplication and a worker killed mid-send, Redis loss, real response headers (CSP, `nosniff`), Drive,
   Meta, WhatsApp, Telegram, SMS, email delivery, the scheduler: need the sandbox, with a channel account each.
4. Turnstile against the real Cloudflare siteverify (test keys `1x00000000000000000000AA` pass and `2x00000000000000000000AB` fail are
   the documented ones): one manual check.
5. `scripts/conv_load_test.py` against the sandbox (it refuses a production host and stops on 5 % errors).

## 6. Follow-ups by owner

| Owner | Item |
|---|---|
| CA1 core | O-1 (`download_attachment` test allow-list, `nosniff`), O-3 (CSAT kill-switch re-check) |
| Owner | Run `scripts/prod_config_check.py` on the production server once (read-only) |
| Owner (the person) | Section 5, items 1 to 5 |

## 7. Week of 2026-12-14 to 2026-12-16: regression tests added

`tests/test_conv_qa_week_regressions.py` (33 tests): the `X-Reckon-Key` header of the customer-message API (case, spaces, 200-character
cut, empty header falling back, a wrong key not rescued by a second header, same denial for every failure); the "all articles to
Claude" retrieval mode (another Company's passages and passages without a Company never sent, a Company's huge neighbour cannot push
it over the 12000-token cap, spent budget and provider errors fall back to keywords, instruction-like article text removed, scores in
range); the plain Facebook error (the raw text is never written to the page, each provider code maps to a sentence, run in Node on the
page's own function, every sentence translated); the folded menu strip (wide screens only, button and label, Reset layout clears all
three flags, strings in Bangla, asset version moved); the fake-flag guard (every `*fake*` switch the code reads is caught, off-words,
unreadable file is not clean, values never printed).
The integration-test steps for the end are in `docs/conversation-agent/acceptance-checklist.md` sections 10 and 11; steps that need
the owner's credentials are marked **[OWNER]**.
