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
