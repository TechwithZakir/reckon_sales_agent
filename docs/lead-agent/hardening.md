# Lead agent hardening (analysis.md section 4, ranks 1-3)

Built without any owner decision. Ranks 4 onward, 15 (observability) and everything in section 5 are not touched.

| Rank | What changed | Where |
|---|---|---|
| 1 | robots.txt is checked for **every** URL (research and directory crawler), once per site per run. 4xx = no rules; 5xx, 429, timeout, connection failure or unsafe address = fail closed ("try again later", report `Failed`, nothing crawled). `Crawl-delay` is honoured (max 30 s) and at least 1 s separates two requests to one site. Fetched pages are cached 1 hour (key = SHA-256 of the URL, Frappe cache). User-Agent gets `(+contact URL)` from `crawler_contact_url` on platform settings if it exists, else the site URL; private/local URLs are left out. `FetchError` now has `status` and `transient`. | `research/politeness.py`, `research/crawl.py`, `research/url_safety.py`, `research/runner.py`, `connectors/directory_crawler.py` |
| 2 | One extractor (`research/extract.py`): JSON-LD (also `ContactPoint`, `sameAs`), `mailto:`, `tel:`, `wa.me` / `api.whatsapp.com` click-to-chat, text; social links normalised per network (share buttons, post links and logins dropped); emails ranked. Used by `research/parser.py` and the directory crawler. `ParsedPage.emails` is now ranked, not sorted; `whatsapp` and `organisation` were added. | `research/extract.py`, `research/parser.py` |
| 3 | `normalize_phone(phone, default_country)` takes a calling code, country name or ISO code (see `calling_code`); the default is the prospect's country, else the campaign market. `phone_status` (Mobile, Landline, Valid, Check number) and `email_status` (Company address, Role address, Free mailbox, Other domain, Invalid) feed a new "Phone and email check" column in Prospect Review. Bangladesh behaviour is unchanged. No libphonenumber dependency: Bangladesh is checked in detail, other countries by length. | `discovery/normalize.py`, `api.review_queue`, `page/sales_review/` |

## Notes
- No DocType change, no patch, no migration. WhatsApp-capable numbers are read by the parser but not stored (a field on
  `Sales Prospect` would be a lead-owned DocType change); recorded here as a follow-up.
- A page that redirects to another host is re-checked against that host's robots.txt.
- Tests: `tests/test_lead_hardening.py`.
