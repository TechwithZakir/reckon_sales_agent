# CA4 notes: Help Center and Support assistant

Built from `sprint-plan.md` section 5 and `design.md` (9, 10, 4.2, 7, 17, 18.1). Clean-room: nothing under `enterprise/` was read; nothing was ported from MIT core code (so `SOURCES.md` needs no new entry).

## Decisions
D1 path-based portals `/help/<portal>`; D2 lexical retrieval (BM25), no embeddings, `search.set_reranker` hook; D3 a light answer job, not the full graph; D4 separate quota `USAGE_SUPPORT_AI`; D5 Auto reply never on Email/WhatsApp; D6 business-hours condition not relaxable; D7 only a Company admin may enable Auto reply (typed phrase `AUTO REPLY`, audited); D8 images URL-only (https, Company-listed hosts); D9 Bangla locale throughout; D10-D16 see code comments (kill switch, turn cap, handoff status Open, copilot never sends, uploads in Google Drive only, link allowlist, retry once).

## Config keys
- site config `rsa_support_fake_llm` (truthy: use the scripted fake model when no real LLM is configured; for tests/demos only).
- `rsa_scratch_root` (existing) is used by `DriveDocumentStore` for temporary files; documents persist only in the Company's Google Drive.

## Migration needs
New fields on Help Portal, Help Article, Conv Knowledge Source/Chunk, Conv Assistant Settings, Conv AI Answer (run `bench migrate`). Recommended unique-index patches (lead): Help Article (portal, locale, slug); Help Category (portal, slug); Help Portal (slug) and (custom_domain); Conv Assistant Settings (company). Optional FULLTEXT index on Help Article body_text.

## Lead requests
See the final report of the CA4 session (list kept there so it is not out of date).

## Not verified
Nothing was run on a bench or against a real model. Unverified: Frappe www `context.headers`/response headers, 301 redirects via `frappe.Redirect`, werkzeug Response from guest APIs (sitemap/robots), `frappe.cache`, `filelock`, enqueue kwargs (`job_id`, `deduplicate`), guest POST CSRF for logged-in staff, Desk pages in a browser, Banglish detection (heuristic), real-model answer quality (the eval set uses a scripted fake model).

## Sandbox QA (erpdev.reckon.tech, 2026-12-15)
Seeded a throwaway help center `e2e-reckon` (3 English articles and 1 Bangla article, one with `<script>` and a `javascript:` link) under the one subscribed Company; run through a real browser and the real server stack with the scripted model.
Passed: home, article, Bangla home and article, search page and live-search API, sitemap and robots (via the API), 404 for unknown portal and for a `<script>` path, script shown as text with no dialog, security headers and cache headers, playground answers in English and Bangla with sources, refusal and handoff for refund / legal / no-knowledge / "show me another customer's data", draft for approval with sources, handoff private note plus `needs-human` label plus fixed customer message.
Found and fixed: (1) Help Portal `colour` was a Select of colour names while the Desk page saves `#2563eb` (the save failed): now a Data field; (2) assistant source links used the help center record name, not its address (links 404ed): now the slug; (3) links in customer text used `http://` behind the proxy: now `https://` for real hosts.
After deploying (1) the Help Portal table is unchanged (no existing rows); after (2) re-save or reindex existing help articles so stored chunk links are rebuilt.
Not done: Desk pages as a signed-in user (the pane was not signed in and passwords are never typed by the assistant), Auto reply path with a real model, a real model run of the eval set.

## Resumed development (2026-12-16)
- Auto reply path: `tests/test_conv_assistant_autoreply.py` runs the real graph with fake ports for every Company setting that can stop an automatic send (switch off, minimum sources, turn cap, business hours whatever the flag says, hand-over text) and the auto-resolve quiet time.
- Help Center public pages: a missing article or category on a real help center now shows a friendly "page not found" page (status 404, never indexed, plain text in English and Bangla, link back to the help center). An unknown help center still gives the plain 404. `tests/test_conv_help_notfound.py`.
- Article editor (draft, publish, categories, English and Bangla, live preview, SEO fields), sitemap and SEO tags were already built and are unchanged.
- Still needs the owner: wildcard DNS suffix for portals, making a help center public for a customer, real-company article content.
- Not edited here (other lanes): retrieval, knowledge and embeddings (CA7), data skills (CA8). Their in-progress tests currently fail in the full conversations run (`test_conv_rag_pipeline`, `test_conv_ca5_recheck`, `test_conv_stubs`); not caused by this change.

## Plain article editor (2026-12-17)
- Integration test on erpdev: **New article** opened Frappe's raw Help Article form. Cause: Frappe reads the Desk route `help-article` as the
  *Help Article* record (route names match doctype names), so our page of that name never opened.
- The editor now lives under the Help Center page: `#/help-center/article/<id>` (or `/new`). Code: `public/js/conv/help_article_editor.js`
  (loaded on demand by `page/help_center/help_center.js`). The old `help-article` page is a redirect stub only.
- Screen: Title, Language (the help center's languages), Topic, Text with live preview, **Save draft** / **Publish** (a new article is
  saved first, then published after a confirmation), more options folded away (summary, single Q&A, hide from search, search title).
  The web address is made by the server from the title and is never shown or sent.
- Bangla rows: `translations/conv_ca4_bn.csv` (4 rows). Tests: `tests/test_conv_help_editor.py`.
- For the lead: `public/js/conv/conv_routes.js` could send `Form/Help Article/<id>` to `help-center/article/<id>` (today it goes to the list).
  The stale `help-article` Page record on erpdev can stay; nothing links to it.

## Integration test follow-ups (2026-12-17)
- **B-17 cache:** public help pages sent `max-age=300, stale-while-revalidate=600`, so an archived or unpublished article could stay visible for up to
  15 minutes in a browser or CDN (we cannot purge those). Now article pages and not-found pages are `no-cache` (always re-checked), and the home,
  category and search pages are `public, max-age=60` with no stale serving. Rule in `www/help/index.py::cache_control`. The 60-second server cache
  of search results is the only other copy.
- **B-18 Bangla headline:** the Support assistant "knowledge" card showed the server's English sentence. The page now builds the headline from the
  numbers with translatable sentences (`headline()` in `support_assistant.js`). The remaining server-written English there (`mode_text`, vector
  notes in `assistant/knowledge.py`, owned by CA7) has Bangla rows now, so it translates too; source "problem" texts from the server are still English
  (CA7: send a code or a translatable sentence).
- **Delete:** a draft or in-review article that was never published (`published_at` empty) can be deleted for good from the editor (Delete button,
  plain confirmation). Managers only, Company-checked on the server, one audit entry `help_article_deleted` (ids only). Anything that was ever public is
  archived instead. API: `delete_article`; rule: `admin.can_delete_article`.

## WhatsApp automatic replies (WA4, 2026-12-17)
Extends the existing decision path; nothing forked. `policy.decide_send` runs first (approved sources only, hand over for "must hand over" topics and
when unsure, opt-outs, budget, turn cap, working hours). On a WhatsApp inbox `graph.decide` then applies `assistant/whatsapp.apply_whatsapp_policy`,
which can only make the result stricter. Facts are read fresh by the worker in `FrappePorts._whatsapp_facts` (Company-filtered); `usage.run_for_message`
still re-checks the subscription, Company ownership and the message, and the AI budget is reserved as before.
| Gate | Result |
|---|---|
| Owner has not switched the inbox on (default) | **silent**: block, `whatsapp_auto_off`; no reply, no draft, no hand-over, no AI call, nothing recorded (checked in `graph.guard`, before any search or model call) |
| 24-hour window closed | hand over to a person with an internal note; no free text and **never a template** (`window_closed`) |
| Hourly limit (3 per conversation, 100 per Company) | hand over (`rate_limited`) |
| Test mode (dry run, default on when switched on) | draft, written not sent (`dry_run`) |
| First reply to a contact nobody has written to, and "Trust new contacts" is off | draft (`new_contact`) |
| Contact opted out, blocked or do-not-contact | block (existing rule) |
- Switches are per inbox, stored in the hidden `whatsapp_json` field of Conv Assistant Settings (**new column: needs a migrate**, no deploy done).
  Page: Support assistant, "Where it answers", a box under each WhatsApp inbox. API `set_whatsapp_inbox`; only the owner right `enable_auto_reply`
  can turn on auto, trust new contacts, or turn test mode off. The plain mode list cannot set "Auto reply" on WhatsApp. Turning the Company switch off
  clears every WhatsApp switch. Each change is audited (`whatsapp_auto_reply_switches`).
- Audit: `assistant_whatsapp_reply` per assistant reply (answer id, `sent` / `dry_run` / `waiting_for_approval`, source ids, reasons; no text).
- The fixed hand-over and away texts go through the same overlay (no unseen send in test mode, none outside the window).
- Identity for data lookups is unchanged: a WhatsApp phone counts as verified only through `data_guard` (CA8).
- Tests: `tests/test_conv_whatsapp_auto.py`. Bangla rows in `translations/conv_ca4_bn.csv` for the lead to merge.

## One plain 404 on every public page (2026-12-17)
The owner saw Frappe's "Server Error, 404, There was an error building this page" with a traceback on `/help/qa-help` (a private test portal): raising
`frappe.DoesNotExistError` from a www page goes through Frappe's error page, which prints the traceback (always in developer mode). Now the help route,
`/f/<slug>` and `/l/<code>` do **not raise**: `conversations/helpcenter/plain404.apply(context)` sets status 404, no-store, noindex and a short
English plus Bangla page ("This page does not exist", link to the main site). Unknown, private, archived, not subscribed and unparseable routes all give
the same page, with nothing about the portal. Sitemap and robots for a missing portal answer a plain uncached 404. Still raising (CA3 lane, their html is
under the asset-version guard): `www/chat/frame.py`, `www/chat/index.py`, `www/rate/index.py` for a bad key or token. Use the same `plain404.apply` plus the
`{% if not_found %}{{ plain_404 | safe }}{% else %}…{% endif %}` wrapper in their html (and bump the asset version).
Tests: `tests/test_conv_plain404.py`. A new Help Center starts private (`published = 0`) and can go public only with a published article.

## Cost of answers and the Support test line (22 Dec 2026)

- **What was wrong.** The answer rows (`Conv AI Answer`) held token counts (a quarter of the characters, an estimate) but the
  estimated cost was never worked out, so it stayed 0. And the usage ledger sink (`usage.record_ai_usage`) only filled rows
  of type "AI Call", so "Support AI Call" rows, which the assistant and the test console reserve, never got a model,
  tokens or cost.
- **Now.** `FrappePorts.record` sets `cost_estimate` from the model the answer used and the price table in
  `providers/ai_pricing.py` (`usage.estimate_cost`; 0.0 when the model has no price, for example the fake test model). The
  sink writes the real tokens and cost onto the Support AI Call row with feature `support_answer`.
- **Support test.** A ledger row of type Support AI Call with feature `support_answer` and no conversation is a run of the
  test console; the Support assistant page shows "Cost so far this month: answers $ · Support test $ (n tests)". Nothing is
  stored with the test question; only counts, model and cost.
- Not a design choice: the 0 cost was a gap, not an ADR decision. Answer-row cost stays an estimate; the ledger holds the
  provider's real figures.

## Multi-turn conversation on every channel (26 Dec 2026)
- History (`assistant/history.py`): the newest 16 sent messages, 3,400 characters. Unsent drafts, private notes and deleted
  conversations are left out. The person's other conversations are read only when the channel proves who they are
  (`data_guard.is_verified`); never for a public comment or an anonymous website visitor. The copilot reads the open
  conversation only, because the team member may not be allowed to see the others.
- Sales journey (frozen `assistant/journey.py`): `context` goes to the answer prompts as quoted data (not for comments);
  `after_reply(company, conversation, message_name, reply_text)` runs once an assistant reply is stored (sent or waiting for
  approval), inside a savepoint. Fixed hand-over and away texts do not call it.
- A short follow-up that finds nothing searches again with the last thing said to the customer; a price follow-up still
  counts as a price question. A bare greeting or thanks gets a natural fixed reply.
- Phone calls: turns are counted from our own replies (incoming ids are hashed), so a call goes past its first turn; replies
  are filed in the conversation. The limit of 6 turns a call still applies. Caller ID can be faked, so a call gets the
  journey's next step but not its summary, and no other chats of that person.
- No migration. Skills `support-answer` 1.4.0 and `support-data-answer` 1.1.0.
