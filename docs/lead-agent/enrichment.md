# Sprint EN1: per-field enrichment with confidence and provenance

New code only (`reckon_sales_agent/enrichment/`, `providers/enrichment.py`). No research/* file, DocType, hook or patch was changed.

| Module | What it does |
|---|---|
| `enrichment/contract.py` | `FieldValue` (field, value, source type, source URL, observed_at, method, confidence 0-1, verified). Fields: website, phone, email, address, category, social_links, decision_maker_name, decision_maker_title. |
| `enrichment/merge.py` | `merge_field` / `merge_all`: best value per field. |
| `enrichment/planner.py` | `plan_steps`: next steps cheapest first within the Company's budget. |
| `enrichment/email_check.py` | `check_email`: syntax, MX (injected resolver), role, disposable, free mailbox -> deliverable / risky / undeliverable / unknown. Sends nothing. |
| `enrichment/extractors.py` | Pure helpers: `jsonld_business`, `tel_links`, `mailto_links`, `sitemap_urls`, `contact_pages`. |
| `enrichment/service.py` | The only module that imports frappe. `apply_merge(company, prospect, results)` writes through the prospect doc, keeps per-field provenance in `provenance_json`, logs one `enrichment_applied` activity. |
| `providers/enrichment.py` | `EnrichmentProvider` protocol + `FakeEnrichmentProvider` (tests only). No real provider exists. |

## Merge rules
1. Base confidence = the observation's own, else the source default: Places API 0.95 > on-site JSON-LD 0.85 > on-site tel:/mailto: 0.80 > paid provider 0.70 > on-site text 0.60 > directory 0.50 > search snippet 0.35 (manual entry 0.90).
2. Staleness: score x 0.5^(age / half-life); half-lives per field (phone 365 d, email 270 d, decision maker 180 d ...); floor 0.2; unknown age = 0.5.
3. `verified` x1.15, `failed` x0.3.
4. Values are compared by canonical form (phone E.164, email lower case, website domain, social host+path).
5. Corroboration: one vote per source **type** (a source repeating itself counts once); votes combine as noisy-or, so agreement raises confidence.
6. Conflict: the winner's confidence is multiplied by `1 - 0.5 x rival score`; the rival is kept as `runner_up` and stored in provenance.
7. `service.plan_updates` writes a column only when confidence >= 0.5, and replaces an existing value only if it beats the old one by 0.2 (a value with no recorded confidence counts as 0.6). Otherwise the rival is stored under `provenance[field].rival` for the reviewer.

## Waterfall (cheapest first)
own-site home (1) -> JSON-LD (1) -> contact page (2) -> sitemap (2) -> paid provider adapters (their `cost_units`, only when `allow_paid`). A step is chosen only if it fills something still missing; a step is skipped (and listed in `skipped_for_budget`) when the remaining Company budget cannot pay for it. Planning never calls a provider.

## Email classes
`undeliverable`: bad syntax, no MX/null MX, disposable domain. `risky`: role address (info@, sales@ ...) or free mailbox. `unknown`: MX lookup timed out or was not run. `deliverable`: syntax + MX ok, personal-style address on a company domain. This is evidence, not proof: nothing is sent.

## Security
- Any fetch must go through `research/url_safety.fetch` (public IPs only, pinned IP, validated redirects). `extractors.sitemap_urls` keeps same-host http(s) `<loc>` only and refuses DOCTYPE/ENTITY documents.
- `apply_merge` requires the server-resolved Company to own the prospect (`TenantMismatch` otherwise); never pass a Company from the browser.
- Provenance stores values and source URLs already on the prospect/page, never tokens or signed URLs. Page content stays untrusted data.

## Tests
`tests/test_enrichment_core.py`, `tests/test_enrichment_service.py`.

Follow-ups for the lead and runner call sites: `docs/lead-agent/en1-lead-requests.md`.
