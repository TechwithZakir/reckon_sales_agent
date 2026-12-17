# Combined UI test: Lead Agent area (erpdev, 2026-12-17)

Tested on erpdev.reckon.tech as Administrator in Claude in Chrome, after the deploy of `76ed82b`. Production was not opened. No deploy, migrate or restart was run. Nothing was sent. All test data was created by this pass (names start with "ZZ Import" or "ZZ Merge Test") and deleted afterwards. The Administrator language was set to Bangla for the checks and put back to English. The "Allow the Chrome extension" switch was turned off and on again (confirmed on again after a reload).

Not tested: the Chrome extension itself (it cannot be loaded here), and the Google Places key and the real Anthropic key (owner items).

| Area | Page or flow | Result | Evidence | Defect |
|---|---|---|---|---|
| Pages | Review queue, Capture Studio, Find customers, Coverage Map, Sales Analytics, Data Protection, Save to Reckon (desk token page), Agent Studio, Setup | PASS | Each loads, shows plain text, no script error caught while opening all of them | |
| Lists | Sales Prospect, Sales Campaign, Sales Campaign Member, Sales Import Job lists | PASS | All open with rows and no script error | |
| Capture | Capture Studio import preview (5 rows) | PASS | total 4, importable 2, 1 repeat, 1 already a prospect, 1 bad email; nothing saved | |
| Capture | Start import without saying where the list came from | PASS | Refused: "Say how these people were gathered or how they agreed ..." | |
| Capture | Start import with a statement | PASS | Job IMP-01575 Done: 2 created, 1 already known, 1 repeat; blank row skipped | |
| Entity | Duplicate candidates for same-website pair | PASS | Reported as exact: "Same website", "Name matches (100%)" | |
| Entity | Merge preview, merge, last merge, undo | PASS | Duplicate went to Merged then back to Pending after undo; "nothing deleted" | |
| Entity | Merge preview with a missing record | PASS | Plain "not found" error, no crash | |
| Map | Coverage numbers and CSV download | PASS | 62 prospects, CSV header and rows returned | |
| Territory | Country and city list; "split this area" on a place with no parts | PASS | Returns Bangladesh, India and others with Bangla names; empty list when it cannot split | |
| Analytics | Overview, source quality, failed queries | PASS | All return data | |
| Cost | Usage limits for the extension | PASS | Hourly and daily used and limit shown | |
| Data protection | Policy, consent wording, classification, outreach check | PASS | Wording returned; do-not-contact makes the check "block" with "asked not to be contacted" | |
| Data protection | Delete a prospect without typing its ID | PASS | Refused: "Type the prospect ID to confirm the erasure." | |
| Data protection | Delete a prospect with the ID typed | PASS | Contact details erased; log row shows only masked phone "+880********02" | |
| Data protection | Delete-a-person preview | PASS | Counts only (1 prospect, 0 members, 0 in CRM) | |
| Token page | Page text, "Allow extension" switch off and on | PASS | Setting changed and restored (read back as on) | |
| Privacy | /lead-capture-privacy without sign-in | PASS | HTTP 200, title and headings present, mentions Google, deletion, 90 days, contact | |
| Bangla | Review queue, Capture Studio, Find customers, Coverage Map, Data Protection, Save to Reckon | PASS | Pages are Bangla; only raw data values (source keys, city names, model name) stay English | |
| Bangla | Sales Analytics, two advice lines from the picture and video tips | FAIL | "N creative(s) are waiting for approval ..." and "Each approved creative cost about ..." stay English; they are built in `agents/analytics_media.py` without translation | D-2 |
| Bangla | Capture Studio job list label "Lead import", status "Completed" on Find customers | FAIL (minor) | Raw label and status shown in English | D-3 |
| Phone width 390 px | All seven pages | PASS | No page-level sideways scroll (width stays 386); wide tables sit inside their own scroll area. Review queue still overflows its own row by about 6 px (accepted earlier) | |
| Keyboard focus | Data Protection | PASS | Ring on every control | |
| Keyboard focus | Review queue, Sales Analytics, Capture Studio, Find customers, Save to Reckon | FAIL | Many fields, selects, links and small buttons show no focus ring (for example Review queue 34 of the first 40 controls, Sales Analytics 27 of 36) | D-1 (fixed, not deployed) |
| Not tested | Chrome extension (all steps) | BLOCKED | Cannot be loaded here; waits for the owner | |
| Not tested | Live Anthropic and Google Places calls | BLOCKED | erpdev AI key invalid; Places key is an owner item | |

## Counts

PASS 20, FAIL 3, BLOCKED 2.

## Defects

- **D-1 Missing keyboard focus ring on five Lead Agent pages.** Fixed in the commit that adds this file: each page now adds a focus rule for its own page only. Test `tests/test_ui_focus_lead_pages.py`. Fixed, not deployed (front-end change; goes live after the next deploy).
- **D-2 Two advice lines under Sales Analytics are English in Bangla.** In `reckon_sales_agent/agents/analytics_media.py` (also the other tips in that function). The module is a pure function with no translation; it needs `frappe._()` at the call site or in the page, plus rows in `bn.csv` (lead-owned). Not fixed.
- **D-3 Raw "Lead import" label and "Completed" status stay English in Bangla.** Cosmetic. Not fixed.

## Leftovers on erpdev

- Import job IMP-01575 cannot be deleted because a billing record (Sales Usage Ledger) points to it; it stays. It holds only the counts of the throwaway import.
- Erasure log rows from the delete tests stay by design (masked values only).
- Other testers' "ZZ ..." prospects and campaign QA data were not touched.

## Re-test after the deploy of 89486de (includes 0e56eff)

| Area | Page or flow | Result | Evidence | Defect |
|---|---|---|---|---|
| Keyboard focus | Capture Studio, Find customers, Save to Reckon | PASS | 0 controls without a ring | D-1 fixed and deployed |
| Keyboard focus | Review queue, Sales Analytics | PASS | Only 2 and 14 controls left without a ring; these are disabled buttons and paging controls that cannot take focus | D-1 |
| Bangla | Sales Analytics advice lines, "Lead import", "Completed" | PASS | No English left except campaign names (data) and "1 hour ago" (Desk's own time text) | D-2, D-3 fixed and deployed |
| Phone width 390 px | Review queue rows | PASS | Rows end at 381 px (was 396); page width stays 386 | overflow fixed |
| Language | Administrator back to English | PASS | Read back as en | |

### Added to the re-test (after 89486de)

| Area | Page or flow | Result | Evidence | Defect |
|---|---|---|---|---|
| Entity | Review queue "Compare" dialog with two throwaway duplicates | PASS | Dialog shows both records side by side, "Match 100%", two preview buttons; Merge worked (status Merged); undo returned it to Pending; throwaways deleted | |
| Bangla | "Running" | PASS (by file) | Row is in `bn.csv`; no job was running to see it on screen | |
