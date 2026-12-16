# Lead import v2 (sprint LA2)

One import path for a CSV file or a Google Sheet, in Capture Studio > Import. Code: `reckon_sales_agent/leadimport/`,
endpoints `api_leadimport.py`, screen `page/capture_studio` (Import tab only).

## What the user does
1. Upload a CSV, or paste the link of a Google Sheet shared as "Anyone with the link" (Viewer). Only the link is used: no Google
   sign-in, nothing is written to the sheet, no token is stored. Large files: up to 20,000 rows / 6 MB.
2. Check the column guesses in the one mapper (company, full or first/last name, email, phone, website, address, city, country,
   industry, tags). Needs a name column and one of email, phone or website.
3. Choose what the rows are and where they came from, and write the source or consent statement (required, 10+ characters).
4. **Check the file**: nothing is saved. The preview counts what will be added and what will be left out, with examples:
   already a prospect, already a CRM lead, on the do-not-contact list, repeated in the file, unusable rows, and wrong
   email, phone or website values (these values are dropped, the row survives when another way to reach the business remains).
5. **Import**. A background job adds the rows; the page shows progress. Left-out rows can be downloaded with the reason.
6. A stopped import (worker restart, monthly limit used up) shows **Continue the import**.

## What is stored
* One **Sales Prospect** per new row: review status **Pending**, source type **`import`**, `external_id` = job + row number,
  `sources_seen` = `import`, tags (file tags + tags given on screen), normalised name, phone and domain.
* **Consent or source statement on every record**: `consent_source` = the statement (clipped to the 140 characters of the field,
  prefixed by the chosen basis), `consent_date` = today, and the full text, the job name, the importer and the date per field in
  `provenance_json`. `review_notes` names the job and row.
* Existing prospects and CRM leads are never changed; do-not-contact people are never added (the same rule as the People import).
* Mode "People who already agreed to hear from us" hands the same file and column choices to the existing People import
  (`campaigns/import_service.py`), which creates Approved prospects for campaigns. Website, address and country are not People
  fields and are left out in that mode.

## How it works
* Job record: the existing **Sales Import Job** DocType is reused, so no DocType change is needed. A lead job is recognised by its
  `mapping` field holding `{"v": 2, "columns", "options", "prepared", "cursor", "note"}`; `problems` holds every left-out row
  (row number, reason, original cells; capped at 20,000), `payload` holds the file until the job is Done.
* The worker (`leadimport.service.run_job`, queue `long`) first decides what can never import (unusable rows and rows repeated in
  the file) once, then works in batches of 200. Before each batch it reloads what exists in the database (prospects, CRM leads of
  the Company, suppression entries) so duplicates created meanwhile are seen. After each batch the cursor, the counts and the
  problems are committed together; that is the resume point. A crash or the monthly limit sets status Failed with a note and keeps
  the file; "Continue" re-queues it and no row is imported twice.
* **Re-checks in the worker**: the Company exists, `assert_entitled(company)` (subscription and enabled), the user who started the
  import still holds an admin or manager role, and the monthly **Discovery Result** budget has room. New prospects are charged
  one unit each to that ledger (`reserve`) per batch; when the budget is used up the job stops at the exact row.
* Pure modules (no Frappe): `mapper.py`, `clean.py`, `classify.py`, `sheets.py`, `errors.py`. `connectors/csv_import.py` (the
  discovery connector for an attached CSV) now uses the same mapper, so "Company", "Web" or "Mobile" headers and semicolon
  files work there too.

## Security notes
* Sheets: the address is rebuilt from the sheet key and tab number; only `https://docs.google.com` and Google download hosts are
  called, redirects are followed by hand (max 4) and each hop is host-checked, response size is capped, no credentials are sent.
  A private sheet answers with a web page; that is reported as "share it with anyone with the link".
* All endpoints resolve the Company on the server (`current_company()`); none takes a Company. Writes need an admin or manager.
  Job status, error file, resume and discard check the job's Company.
* The error file defuses spreadsheet formulas (cells starting with `= + - @` get a leading quote). It is built in the browser
  from the response; nothing is written to disk or Drive. The saved file content is removed when the job is Done (kept while a
  stopped job can still continue; **discard** removes it).
* Imported text is untrusted data: it is only stored, normalised and shown escaped.

## Changes needed in lead-owned files (not done here)
* `translations/bn.csv`: merge `translations/leadimport_bn.csv` (kept separate because `bn.csv` has other sessions' edits).
* Optional: a patch is not needed; no DocType or hooks change was made. `api_segments.import_preview/import_start/import_status`
  are no longer called by the screen; keep them for API users or remove later.
* Built: `leadimport.service.purge_stale_payloads` clears the saved file of imports that stopped (Failed) more than 7 days ago; imported rows stay. **Lead to register** under `scheduler_events["daily"]` in `hooks.py`: `"reckon_sales_agent.leadimport.service.purge_stale_payloads"`.

## Tests
`tests/test_leadimport_core.py` (mapper, cleaning, classification, Sheets link rules, error file, connector),
`tests/test_leadimport_service.py` (preview and worker on the fake site: suppression, duplicates, repeats, permission loss,
budget stop and resume, crash and resume, tenant checks), `tests/test_leadimport_ui.py` (endpoint shape, Bangla coverage).

## Shared phone numbers

One phone number can serve different businesses (a switchboard, a shared mobile). The import therefore no longer treats a
phone number alone as a duplicate:

- **Already in your prospects:** the phone counts only when the business name is also alike
  (`PHONE_NAME_THRESHOLD`, 0.8, the same rule as entity resolution). A row without a business name cannot be told apart
  and still counts as the same. Email and website matches are unchanged.
- **Repeated in the file:** the same phone and the same business name.
- **Do-not-contact list:** unchanged. A phone on that list blocks every row that uses it, whatever the name.
- **CRM leads:** unchanged (phone alone), because CRM keys carry no business name.

### Known limit

Phone numbers on CRM leads are still matched on the phone alone (CRM keys carry no business name), so a shared
switchboard number held by a CRM lead can still make a row show as "Already in your CRM". Accepted for now.
