# UI bug list, Lead Agent area, round 1 (test and list only)

Date: 2026-12-17. Site: erpdev.reckon.tech only, as Administrator, language `en` (read back before the run; it was `bn` for a while
because another tester was checking Bangla, so I waited). Built-in checks done in my own Chrome tab, closed at the end.
All test records were named `QA3-` and have been deleted (see "Cleanup"). Nothing real was sent. Nothing was fixed in this round.

## Coverage

PASS = no defect found in that column. FAIL = at least one bug (id in the last column). "n/t" = not tested (reason below the tables).

| Page | Navigation | Controls | Forms | Events | Responsive | Console | Bugs |
|---|---|---|---|---|---|---|---|
| Find customers (lead-finder) | PASS | FAIL | n/t (launch needs live providers) | PASS | PASS | PASS | LA-012 |
| Capture Studio (import, forms, segments tabs) | PASS | PASS | FAIL | PASS | FAIL (390 px) | PASS | LA-001, LA-002, LA-007, LA-008 |
| Review new leads (Review queue) | PASS | FAIL | FAIL | PASS | PASS | PASS | LA-003 to LA-006, LA-009, LA-010 |
| All leads and contacts (Sales Prospect list and form) | PASS | PASS | FAIL | PASS | n/t | PASS | LA-013, LA-014, LA-015, LA-017 |
| Do-not-contact list (Sales Suppression Entry) | PASS | PASS | PASS | PASS | n/t | PASS | LA-015, LA-016 |
| Sales Analytics | PASS | PASS | PASS (search not verified) | PASS | PASS | PASS | none |
| Coverage Map (prospect-map) | PASS | PASS | n/a | PASS (no zoom or pan: it is a table, not a map) | PASS | PASS | LA-011 |
| Territory (catalog, split place, via API and Lead Finder fields) | n/a | n/a | PASS | n/a | n/a | PASS | none |
| Data Protection | PASS | PASS | PASS (invalid values did not save; message not seen) | PASS | PASS | PASS | none |
| Save to Reckon token page (lead-capture-tokens) | PASS | n/t (Create/Switch off change connections and keys) | n/t | PASS | PASS | PASS | none |
| Privacy page /lead-capture-privacy | PASS (200; /xyz gives 404) | PASS | n/a | n/a | n/a | PASS | none |
| Lead searches, Lead scores, Scoring rules, Lead source settings (list pages) | PASS | PASS | n/t | PASS | n/t | PASS | LA-015 |
| People in campaigns (Sales Campaign Member list) | PASS | PASS | n/t (created by "Add to campaign": no duplicate) | PASS | n/t | PASS | LA-015 |
| Sales Import Job (via Capture Studio "Recent imports") | PASS | PASS | PASS (bad file, empty file, empty statement, double click) | PASS | n/t | PASS | LA-001 |
| Get started (sales-setup), Home (sales-agent) | PASS (load only) | n/t | n/t | n/t | n/t | PASS | none |

Widths: 390 px and 768 px checked with same-site frames on the seven Lead pages (Capture Studio and Review queue at 768 as well),
1280 px on all seven; 1914 px is the real window. Console: no script error on any route change or action.
Requests: no 4xx or 5xx seen from the page calls; page loads 0.5 to 2.5 s (first load of the Coverage Map took longer than 2 s).

## Bugs

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| LA-001 | Capture Studio | Open at 390 px width, Import tab, load a CSV, look at the "Read sheet" / sheet row | Every control inside the card | The `cap-sheet-go` button's right edge is at 434 px, the card ends near 378 px; the button is cut off | medium | `page/capture_studio/capture_studio.js` (`.cap-two` layout, no wrap at small width) |
| LA-002 | Capture Studio and Review queue | Import a CSV whose name is `QA3-Gamma <b>x</b>`; in Review queue tick it and press Approve, then Yes | Import refuses or cleans names with `<` `>`, or Approve says why | Import accepts the name. Approve fails with "Something went wrong with this record. Nothing was changed for it." Error Log: `NameError: Name cannot contain special characters like '<', '>'` | medium | lead import service, `crm_sync.sync_to_crm`, `api_v1_leadqueue.py` |
| LA-003 | Review queue | Tick 50 rows (Select this page) and press Defer | A confirm like Approve and Reject have (Defer moves many records at once; "Research again" queues provider work) | Defer and Research again run at once with no confirm. I put 50 prospects aside by accident this way (restored, see below) | medium | `page/sales_review/sales_review.js`, `api_v1_leadqueue.py` |
| LA-004 | Review queue | Click Approved tab, click a row link, press Back | Back returns to the tab I was on, the URL shows it | The URL stays `#` for every tab; Back returns to the page with "To review" | low | `sales_review.js` |
| LA-005 | Review queue | Search `zzzzqq` | "No prospects match your search" | Says "Nothing to review" (reads as if the queue is empty) | low | `sales_review.js` |
| LA-006 | Review queue, Skipped records tab | Open the tab | A switch or a link to turn the log on | Text says "Ask your administrator to turn on the skipped-records log" even for the administrator | low | `sales_review.js` |
| LA-007 | Capture Studio, Review queue | Import one row; press Reject on one row | "Import 1 row", "Reject 1 prospect?", "1 email address looks wrong" | "Import 1 rows", "Reject 1 prospects?", "1 email addresses look wrong" | low | `capture_studio.js`, `sales_review.js` |
| LA-008 | Capture Studio | Press "Import" with the "Say more about the source" box empty or only spaces | Error under that box | Error appears as a toast at the top, away from the field | low | `capture_studio.js` |
| LA-009 | Review queue, bulk dialogs | Tick a row; open Add to list, Add to campaign, Add tag with an empty field | Specific dialog titles and button names; campaign shown by name | Add to list (no lists) opens a dialog titled "Message"; every dialog button is "Do it"; the campaign dropdown has a blank first option and shows `CAMP-01545` as well as the name; an empty field shows Frappe's "Following fields have missing values" | low | `sales_review.js` |
| LA-010 | Review queue, Add tag | Add tag `<b>x</b>`, then a 300-character tag | A clear refusal or the text as typed | `<b>x</b>` is saved as `bxb`; the long tag is cut to 40 characters; both say "Tag added" | low | `api_v1_leadqueue.py` |
| LA-011 | Coverage Map to Review queue | Click a number in the map; look at the browser tab title | Title "Prospect Review" | Title stays "Coverage Map" until you leave the page | low | `page/prospect_map/prospect_map.js` (route options navigation) |
| LA-012 | Find customers, step 2 | Open the page, step Source, do not pick a source | A hint saying why Continue is off | Continue is disabled with no tooltip or text | low | `page/lead_finder/lead_finder.js` |
| LA-013 | Sales Prospect form | Open a prospect; set Email `not-an-email`, Save; set Website `javascript:alert(1)`, Save | A field error for each | The bad email is erased and the save succeeds with no message; the website is saved as `https://javascript:alert(1)` | medium | Sales Prospect controller (validate), `lead_import` cleaning |
| LA-014 | Sales Prospect form | Set Business Name to 400 letters, Save | Plain message "Business name is too long (140 characters at most)" | Stock Frappe text that repeats the whole value | low | Sales Prospect DocType length message |
| LA-015 | List pages | Open "All leads and contacts", "Do-not-contact list", "Lead searches", "Lead scores", "People in campaigns" from the sidebar | Page title matches the sidebar name | Titles are the DocType names: Sales Prospect, Sales Suppression Entry, Sales Discovery Campaign, Sales Qualification, Sales Campaign Member | low | shared DocType/workspace JSON (lead-owned) |
| LA-016 | Do-not-contact list form | New entry, Reason `QA3 test` | Dropdown only, plain error | The Reason accepts typing and answers with Frappe's stock "Reason cannot be ... It should be one of ..."; saved records get a random 10-letter ID | low | Sales Suppression Entry DocType (lead-owned JSON) |
| LA-017 | All leads and contacts list | Look at a prospect not yet scored | Empty status shows nothing or "Not scored" | An empty dark badge shows in the Qualification Status column | low | Sales Prospect list settings |

## Items I could not test, and why

- Chrome extension: cannot be loaded here (skipped, as told).
- Creating or switching off connections on the token page: it makes or revokes `rsk_` keys; the owner has not allowed that.
- Launching a Lead Finder search, "Research again" beyond one throwaway row, Download CSV click: they call live providers or download a file; the CSV and coverage data were checked through the API earlier.
- Two-tab realtime update, keyboard Tab order across every page, slow or failed request: only partly covered (focus rings were verified in the earlier re-test; no spinner stuck; no failed request seen).
- Lead Finder form fields (Business name etc.) and Data Protection invalid-value messages: saved settings, so I did not change them beyond one invalid-number save that did not persist (the five number fields read back 180, 180, 30, 730, 30, which are the defaults).
- Sales Analytics search box: typing did not change the row count in my script; needs a human check.
- Bangla: not in scope (separate check).

## What I did by mistake, and what I restored

In the Review queue I ticked "Select this page" before my search filter had applied and pressed Defer: 50 prospects went to Deferred. I rebuilt each previous status from the Activity log
(5 with a CRM lead: Approved; 45: Pending) and wrote it back. Counts read back: Pending 45 (41 plus my 4 test rows), Approved 15, Rejected 2, Merged 2, Deferred 0. The activity log keeps 50 "prospect_deferred" rows.
"Research again" on a throwaway row queued research once; the usage rows for it were deleted with the record.

## Cleanup

Deleted: prospects PROS-001583, 1584, 1585, 1587; CRM Lead CRM-LEAD-2026-00053 and its 2 notes; campaign member SCM-001592; suppression entry; import jobs IMP-01581, IMP-01582, IMP-01586 with their usage rows;
the throwaway qualification and research report; all their activity rows. Left: IMP-01575 (earlier pass) and one Error Log entry from LA-002. Language read `en` at the end; I never changed it.
