# EN1: requests for lead-owned files and runner call sites

No migration is required by EN1 as shipped (provenance lives in the existing `Sales Prospect.provenance_json`).

## Runner call sites (research/* is not edited by EN1)
1. `research/runner.py::research_prospect`, after `_reestablish_from_website(prospect, pages)`: build observations from the parsed pages
   (`ParsedPage.emails` -> `onsite_contact_link` or `onsite_text`, `.phones`, `.social_profiles`, `.organisation`), plus
   `enrichment.extractors.jsonld_business(result.text)` per page (`onsite_jsonld`), call `enrichment.merge.merge_all`, then
   `enrichment.service.apply_merge(prospect.company, prospect.name, results)`. Existing provenance can be re-merged with
   `service.observations_from_provenance`.
2. `research/parser.py::parse_html`: `tel_links` / `mailto_links` can replace the tel:/mailto: loops inside `extract_contacts`
   once the parser needs the source type (tel:/mailto: are stronger than free text).
3. `research/crawl.py`: fetch `/sitemap.xml` through the existing politeness + `fetch`, feed it to `sitemap_urls` and `contact_pages`
   to choose the 2-3 extra pages instead of `INTERESTING_PATHS` only.
4. Email: call `check_email(email, resolver)` with a real resolver (dnspython `resolve(domain, "MX")` raising `LookupError` on NXDOMAIN)
   inside a background job, never in the web request; store `verified_status` on the `FieldValue` and the class in
   `Sales Prospect.email_status` (already exists).
5. Budget: the planner's `budget` is the Company's remaining research units (`usage.remaining(company, USAGE_RESEARCH)`); paid steps need a
   new usage type (e.g. `USAGE_ENRICH`) in `constants.py`/`usage.py`.

## Lead-owned changes (optional)
- `Sales Prospect`: `decision_maker_title` Data field (the title currently lives only in provenance).
- `Sales Prospect`: `whatsapp_number` Data field (also requested in hardening.md).
- Sales Agent Settings: per-Company `enrichment_budget_units` and `allow_paid_enrichment` check, default off.
