# Entity resolution v2 and safe merge (Lead Agent sprint LA4)

Code: `discovery/entity.py` (pure, unit-tested), `discovery/dedup.py` (Frappe lookups), `crm_sync.py` (merge, undo),
`agents/data_quality.py` (batch flagging), `api_v1_leadmerge.py` (API). Tests: `tests/test_entity_core.py`,
`tests/test_entity_merge.py`.

## How a new lead is checked
1. **Exact stages** (unchanged, `dedup.find_duplicate`): same source reference, website domain, phone, or name + city.
   The runner folds the record into the existing prospect.
2. **Fuzzy stage** (`dedup.find_candidates`): the old "500 prospects of the same city" scan is gone. Candidates come
   from blocking buckets, each filtered on the Company: same domain, same last-8 phone digits, same name, any of the 3 longest
   name words, a long address word, plus a same-city fallback pool of 1500 (newest first, finds Bangla vs English).
   Rows are then scored by `entity.score_pair`. A fuzzy match at 82% or more is written to `possible_duplicate_of`
   (flag only; a person decides). A fuzzy match is never auto-merged and never reaches 1.0.

## Matching rules (`entity.py`)
- Bangla is transliterated to a Latin skeleton; Md/Mohammad/Muhammad, Sumon/Shumon, Hossain/Hosain, doubled letters,
  vowels after the first letter, word order and legal words (Ltd, Limited, Enterprise, Traders, লিমিটেড, এন্টারপ্রাইজ ...)
  are folded away.
- Address similarity ignores road/house/floor words; numbers count. City names compare after folding (`Dhaka` = `ঢাকা`).
- `score_pair` returns `confidence` (0 to 1), `level` (`exact` / `fuzzy` / `none`) and plain-language `reasons`.
  A shared phone number is `exact` only when the names are near-identical (`PHONE_NAME_THRESHOLD`, 0.8), or when
  the email also matches and the names are at least alike (0.5). Same phone with a lower name similarity is `fuzzy`
  at 0.9 (shared switchboards, mobiles and call centres exist), so it is flagged for a person and never auto-merged.
  Same website stays `exact`. Different cities lower the score.
- Optional `latitude` / `longitude` on a record add a geohash bucket (about 150 m at precision 7); prospects have no such
  fields yet, so only imports that carry them use it.
- Known limits: the transliteration is rough (not a language model), single-word names are matched strictly, and a
  Bangla-only name is found through the address or city pool, not the name word queries (`normalized_name` keeps Bangla as typed).

## Merge (`crm_sync.merge_prospects`, also `review(..., "merge")`)
Both prospects must be in the same Company and the user needs write on both; a merged prospect cannot be merged again.
Moves to the survivor: research reports, qualifications, outreach messages, conversations, chat messages, meetings, CRM
actions, automation runs, tracked links, campaign members (not if the survivor is already in that campaign), contact notes and
profiles, CSAT. Merged into survivor fields: empty fields are filled (never overwritten), `sources_seen` and `tags` are
unioned, `provenance_json` is combined (survivor wins per field), notes are appended with a "[From P-xxx]" marker, CRM
lead / organization / latest research are taken only when the survivor has none, an opt-out (`do_not_contact`) is never lost.
A second CRM Lead of the loser stays untouched and is reported as `extra_crm_lead` in the preview.
The duplicate stays as a record, marked Merged. Nothing is deleted.

## Merge log and undo
Each merge writes a `RSA-MERGE-LOG:` Comment (JSON) on the survivor: rows moved, fields before and after, match confidence, who and
when. `undo_last_merge(survivor)` reverses the latest un-undone merge: rows go back (only those still on the survivor), survivor
fields are restored only where they still hold what the merge wrote (later edits are kept and reported), the duplicate returns
to its previous status and is flagged `possible_duplicate_of` the survivor. Not possible if the survivor itself was merged away.
No migration is needed (the log uses the standard Comment table).

### Proposed DocType (lead-owned, not added): Sales Prospect Merge
Fields: `company` (Link Company, reqd, set from survivor), `survivor` (Link Sales Prospect), `duplicate` (Link Sales Prospect),
`confidence` (Percent), `reasons` (Small Text), `moved_json` (Code JSON), `before_json`, `after_json` (Code JSON), `merged_by`
(Link User), `undone` (Check), `undone_by`, `undone_at`. Company permission rule like the other Sales DocTypes. When it exists,
replace `_write_log` / `_read_logs` / the update in `undo_last_merge` in `crm_sync.py`.

## API (`api_v1_leadmerge.py`; Company from the session, role checked, rate limited)
`list_duplicate_candidates(prospect)` GET, `get_merge_preview(prospect, merge_into)` GET, `merge_prospect(prospect, merge_into, notes)` POST,
`undo_merge(prospect)` POST, `get_last_merge(prospect)` GET.

## UI hooks the review page needs (page/sales_review, a later sprint)
Show `possible_duplicate_of` with a "Compare" action calling `get_merge_preview` (confidence, reasons, fields to change,
records to move), a "Merge" button calling `merge_prospect`, and an "Undo last merge" button (shown when `get_last_merge`
returns a value). The existing `review_prospects(..., "merge", merge_into)` path still works and now uses the same service.

## Data quality
`agents/data_quality.plan_fixes` adds a fuzzy pass using `entity.find_duplicate_pairs` (bucketed, buckets over 150 rows skipped)
and marks the later row `possible_duplicate_of` with a reason such as "likely same business (94%)".

## Security
Every query filters on Company; another Company's prospect looks missing; permission is checked on both prospects; logs hold
ids and field values already visible to the user, no tokens or signed URLs; the merge never sends or publishes anything.

## Edge-case hardening (LA-ENR, 2026-12-16)
Tests: `tests/test_entity_enrichment_edge.py`.
- `normalize_domain` returns "" for platforms and every subdomain (facebook, fb.com, x.com, tiktok, linktr.ee, `web.`/`bd.` hosts) and for the
  bare root of marketplaces and site builders (daraz, wixsite, blogspot, myshopify ...), so two businesses on one platform never count as
  "same website". A subdomain of a builder (`acme.wixsite.com`) is still one business. `www.www.`, trailing dots, ports and junk hosts are folded.
- `normalize_phone` reads Bangla digits, drops an extension (`ext 5`, `x5`) and uses only the first of several numbers.
- `normalize_email` drops a `mailto:` prefix and a trailing dot on the domain.
- Names: Cyrillic and Greek look-alike letters read as Latin; zero-width joiners no longer split a Bangla word.
- The stored `domain` field is folded the same way as the website before comparing and blocking.
- `plan_merge` no longer writes an empty provenance or copies blank text; merge then undo is covered.
