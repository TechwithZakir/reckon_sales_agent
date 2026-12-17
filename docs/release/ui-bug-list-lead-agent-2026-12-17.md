# UI bug list, Lead Agent area, round 1 (test and list only)

Date: 2026-12-17. Site: erpdev.reckon.tech only, as Administrator, language `en` (read back before the run; it was `bn` for a while
because another tester was checking Bangla, so I waited). Built-in checks done in my own Chrome tab, closed at the end.
All test records were named `QA3-` and have been deleted (see "Cleanup"). Nothing real was sent. Nothing was fixed in this round.

## Coverage

PASS = no defect found in that column. FAIL = at least one bug (id in the last column). "n/t" = not tested (reason below the tables).

| Page | Navigation | Controls | Forms | Events | Responsive | Console | Aura theme | Bugs |
|---|---|---|---|---|---|---|---|---|
| Find customers (lead-finder) | PASS | FAIL | n/t (launch needs live providers) | PASS | PASS | PASS |FAIL (LA-021, LA-022)| LA-012, LA-021, LA-022, LA-024 |
| Capture Studio (import, forms, segments tabs) | PASS | PASS | FAIL | PASS | FAIL (390 px) | PASS |FAIL (LA-022)| LA-001, LA-002, LA-007, LA-008, LA-022, LA-024 |
| Review new leads (Review queue) | PASS | FAIL | FAIL | PASS | PASS | PASS |FAIL (LA-022)| LA-003 to LA-006, LA-009, LA-010, LA-022, LA-024 |
| All leads and contacts (Sales Prospect list and form) | PASS | PASS | FAIL | PASS | n/t | PASS |PASS (stock Aura look)| LA-013, LA-014, LA-015, LA-017 |
| Do-not-contact list (Sales Suppression Entry) | PASS | PASS | PASS | PASS | n/t | PASS |PASS (stock Aura look)| LA-015, LA-016 |
| Sales Analytics | PASS | PASS | PASS (search not verified) | PASS | PASS | PASS |FAIL (LA-020, LA-022)| LA-020, LA-022 |
| Coverage Map (prospect-map) | PASS | PASS | n/a | PASS (no zoom or pan: it is a table, not a map) | PASS | PASS |FAIL (LA-018, LA-019, LA-022)| LA-011, LA-018, LA-019, LA-022 |
| Territory (catalog, split place, via API and Lead Finder fields) | n/a | n/a | PASS | n/a | n/a | PASS |n/a| none |
| Data Protection | PASS | PASS | PASS (invalid values did not save; message not seen) | PASS | PASS | PASS |FAIL (LA-019, LA-023)| LA-019, LA-023 |
| Save to Reckon token page (lead-capture-tokens) | PASS | n/t (Create/Switch off change connections and keys) | n/t | PASS | PASS | PASS |PASS (light and dark look right; own CSS variables)| none |
| Privacy page /lead-capture-privacy | PASS (200; /xyz gives 404) | PASS | n/a | n/a | n/a | PASS |n/t (public page, own template)| none |
| Lead searches, Lead scores, Scoring rules, Lead source settings (list pages) | PASS | PASS | n/t | PASS | n/t | PASS |PASS (stock Aura look)| LA-015 |
| People in campaigns (Sales Campaign Member list) | PASS | PASS | n/t (created by "Add to campaign": no duplicate) | PASS | n/t | PASS |PASS (stock Aura look)| LA-015 |
| Sales Import Job (via Capture Studio "Recent imports") | PASS | PASS | PASS (bad file, empty file, empty statement, double click) | PASS | n/t | PASS |PASS| LA-001 |
| Get started (sales-setup), Home (sales-agent) | PASS (load only) | n/t | n/t | n/t | n/t | PASS |n/t| none |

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
| LA-018 | Coverage Map, dark theme | Switch to the dark theme and open the map | Cells follow the theme | The empty and low-count cells stay near white (`#f4f6f8`, `#d6e6f5`) on the dark page; the heat scale is a fixed blue palette and the text colour is the only thing that follows the theme | medium | `page/prospect_map/prospect_map.js` lines 16 (`RSA_HEAT`) and 101 |
| LA-019 | Coverage Map, Data Protection | Open either page; look at the left sidebar | No item highlighted, or the page's own parent | "Home" is highlighted on both pages | low | workspace sidebar JSON (lead-owned) |
| LA-020 | Sales Analytics, Daily activity chart | Look at the right end of the chart | Series labels do not overlap | The four end-of-line labels (Replies, Leads found, Contacted, Positive) are printed on top of each other | low | `page/sales_analytics/sales_analytics.js` (chart label code, near line 261) |
| LA-021 | Find customers | Open the page with the invalid Anthropic key | Plain sentence | Red text "AI is paused: invalid x-api key" (technical words) | low | `page/lead_finder/lead_finder.js` or the usage API text |
| LA-022 | All seven pages | Read the page CSS and JS (no `--aura-*` token is used on any of these pages; `skills/conversations-ui.md` rule 4 says colours come from `--aura-*` and dark is token overrides) | Theme variables, no one-off colours | Own palettes and hard-coded values: `sales_analytics.css` 7-16, 25-31 (own `--ink-2`, `--s1`...`--q8`, dark overrides), 43 (`#fff`), 107-109 (`rgba`, `#1a1a19`, `#f0efec`); `lead_finder.css` 10-12 (`--lfs-ok/warn/bad` hex), 34, 72, 157 (`#fff`), 28 fixed `px` font sizes; `capture_studio.css` 8 (hex), 41 (`#fff`), 16 fixed `px` font sizes; `capture_studio.js` 38 (`#4f46e5`), 239 (status colours); `prospect_map.js` 16, 101; `lead_capture_tokens.css` 9 hex, 5 `px` sizes; inline `style=` attributes: `sales_review.js` 24 (for example line 372), `capture_studio.js` 28, `lead_finder.js` 17, `sales_analytics.js` 15, `prospect_map.js` 7, `data_protection.js` 5. The focus ring I added earlier (commits `ba2494b`, `5a7fd85`) uses `#2b6cb0` in five JS files (sales_review, capture_studio, lead_finder, sales_analytics, prospect_map, data_protection, tokens) and should use the theme primary variable. Accent colour switching was not tried (saved user setting), so these pages probably do not follow another accent | low | the files named; Aura guide `skills/conversations-ui.md` |
| LA-023 | Data Protection | Look at the five "how long to keep" boxes | Same spacing as the other fields | The label sits tight under the checkbox above and the five number boxes are small with no gap before the next label | low | `page/data_protection/data_protection.js` |
| LA-024 | Find customers, Review queue, Capture Studio, Coverage Map | Compare page title with the sidebar name | Same wording | Sidebar says "Find customers", "Review new leads", "Signup forms and lists"; page titles say "Lead Finder Studio", "Prospect Review", "Capture Studio"; the Coverage Map is not in the sidebar at all | low | page JSON `title` files and workspace JSON |

## Items I could not test, and why

- Chrome extension: cannot be loaded here (skipped, as told).
- Creating or switching off connections on the token page: it makes or revokes `rsk_` keys; the owner has not allowed that.
- Launching a Lead Finder search, "Research again" beyond one throwaway row, Download CSV click: they call live providers or download a file; the CSV and coverage data were checked through the API earlier.
- Two-tab realtime update, keyboard Tab order across every page, slow or failed request: only partly covered (focus rings were verified in the earlier re-test; no spinner stuck; no failed request seen).
- Lead Finder form fields (Business name etc.) and Data Protection invalid-value messages: saved settings, so I did not change them beyond one invalid-number save that did not persist (the five number fields read back 180, 180, 30, 730, 30, which are the defaults).
- Sales Analytics search box: typing did not change the row count in my script; needs a human check.
- Bangla: not in scope (separate check).
- Aura accent colours: the accent picker is a saved user setting, so it was not used. Light and dark were switched on the page only (`data-theme` attribute, not saved); the saved theme was not changed.
- Aura guide: `skills/conversations-ui.md` (rule 4: `--aura-*` tokens, dark as `[data-theme="dark"]` overrides). There is no separate `reckon_aura_theme` guide in this repo.

## What I did by mistake, and what I restored

In the Review queue I ticked "Select this page" before my search filter had applied and pressed Defer: 50 prospects went to Deferred. I rebuilt each previous status from the Activity log
(5 with a CRM lead: Approved; 45: Pending) and wrote it back. Counts read back: Pending 45 (41 plus my 4 test rows), Approved 15, Rejected 2, Merged 2, Deferred 0. The activity log keeps 50 "prospect_deferred" rows.
"Research again" on a throwaway row queued research once; the usage rows for it were deleted with the record.

## Cleanup

Deleted: prospects PROS-001583, 1584, 1585, 1587; CRM Lead CRM-LEAD-2026-00053 and its 2 notes; campaign member SCM-001592; suppression entry; import jobs IMP-01581, IMP-01582, IMP-01586 with their usage rows;
the throwaway qualification and research report; all their activity rows. Left: IMP-01575 (earlier pass) and one Error Log entry from LA-002. Language read `en` at the end; I never changed it.

## Round 2 fix status (2026-12-17)

Fixed in code, not yet deployed (the lead sends one combined deploy). Re-test in round 3.

| ID | Status | Where |
|---|---|---|
| LA-001 | fixed | `capture_studio.css` (sheet row wraps, grid children can shrink) |
| LA-002 | fixed | `leadimport/clean.py` (a name with `<` or `>` is refused at import with a plain reason, so Approve never meets it) |
| LA-003 | fixed | `sales_review.js` (Defer and Research again ask first, with the count) |
| LA-004 | fixed | `sales_review.js` (tab choice goes in the address through route options; Back restores the tab) |
| LA-005 | fixed | `sales_review.js` (`emptyText()`) |
| LA-006 | fixed | `api_v1_leadqueue.py` (plain wording) |
| LA-007 | fixed | `sales_review.js`, `capture_studio.js` (singular and plural strings) |
| LA-008 | fixed | `capture_studio.js` (statement error next to the box, focus moves there) |
| LA-009 | fixed | `sales_review.js` (own dialog: specific button labels, campaign and list names, titled empty case, inline "Please fill in") |
| LA-010 | fixed | `api_v1_leadqueue.py` (`check_tag_text` refuses `<`/`>` and over-long tags instead of changing them silently) |
| LA-011 | fixed | `sales_review.js`, `prospect_map.js` (`set_title` on every show) |
| LA-012 | fixed | `lead_finder.js` (hint and tooltip beside the disabled Continue) |
| LA-013 | fixed | `prospect_rules.py`, `sales_prospect.py` (bad email refused, not erased; script addresses refused), `leadimport/clean.py` |
| LA-014 | fixed | `prospect_rules.py`, `sales_prospect.py` (plain length message) |
| LA-015 | fixed (list titles) | `*_list.js` in the five DocType folders set the list title to the sidebar name |
| LA-016 | fixed (message) | `sales_suppression_entry.py`; the random record names need a DocType JSON change (lead-owned, sent to the lead) |
| LA-017 | fixed | `sales_prospect_list.js` (no pill for an unscored prospect) |
| LA-018 | fixed | `prospect_map.js` (heat levels mixed from `--aura-accent` and `--aura-solid`; works in dark) |
| LA-019 | needs lead | sidebar highlight for Coverage Map and Data Protection (workspace sidebar JSON is lead-owned) |
| LA-020 | fixed | `sales_analytics.js` (label room from the text width, no end labels on a narrow chart) |
| LA-021 | fixed | `limits_math.plain_ai_pause`, `api_limits.py`, `rsa_limits.js` |
| LA-022 | fixed except the Save to Reckon page | Aura tokens and classes in the review, map, analytics, finder, capture and data-protection pages; the token page has uncommitted edits from another session, so it is left for them |
| LA-023 | fixed | `data_protection.js` (checkbox rows, labelled number grid) |
| LA-024 | fixed | page titles and page JSON equal the sidebar names (Find customers, Review new leads, Signup forms and lists) |

Chart series colours in Sales Analytics (orange, green, yellow, pink) and the data-driven bar widths stay as colours and `style="width:..."`, because a line must keep its colour and a width comes from the data. The first series follows the theme accent.

## Round 3 status (2026-12-17, erpdev, deployed 9b91493)

Re-tested in a real Chrome tab on erpdev as Administrator (language `en`, nothing real sent). Records named `QA3-` were deleted.

| ID | Round 3 result |
|---|---|
| LA-001 | pass (390 px: no control sticks out; the tab strip scrolls sideways by design) |
| LA-002 | pass (the `<b>` row is left out at import with a plain reason) |
| LA-003 | pass (Defer and Research again ask first) |
| LA-004 | pass (tab is in the address, `?review_status=` / `?tab=`) |
| LA-005 | pass ("No prospects match these filters. Clear the filters to see everyone.") |
| LA-006 | pass (plain wording; no switch exists, see note) |
| LA-007 | pass ("Import 1 row") |
| LA-008 | pass (error under the source box, focus moves there) |
| LA-009 | pass (specific dialog titles, button names, campaign by name, inline "Please fill in") |
| LA-010 | pass (`<b>x</b>` refused, nothing saved) |
| LA-011 | pass (map to review opens with title "Review new leads") |
| LA-012 | pass (hint beside the disabled Continue) |
| LA-013 | pass (bad email and script website refused with a plain message) |
| LA-014 | pass ("A name can be up to 140 characters long. This one has 400.") |
| LA-015 | partly: lists show the sidebar titles; see LA-025 |
| LA-016 | pass (plain reason message; new entries are named `DNC-01610`, the series continues from the highest number) |
| LA-017 | pass (no empty badge) |
| LA-018 | pass (cells follow the dark theme) |
| LA-019 | pass for Coverage map and Data protection (item highlighted) |
| LA-020 | pass (no overlapping chart labels) |
| LA-021 | pass (no "AI is paused: invalid x-api key" text seen; the page showed no pause) |
| LA-022 | pass (no `--aura`-less hex on the seven pages; inline `style` is only data widths and show/hide) |
| LA-023 | pass |
| LA-024 | pass for titles; see LA-026 |

New in round 3 (found and fixed at once):

| ID | Page | Problem | Fix |
|---|---|---|---|
| LA-025 | five list pages (All leads, Do-not-contact, Lead searches, Lead scores, People in campaigns) | My round 2 list scripts replaced the shared list settings, so the intro line and hidden ID column were lost on a direct load | the scripts now add to the shared settings (`sales_*_list.js`) |
| LA-026 | Review queue, Find customers, Save to Reckon token page, Coverage map | Button and title wording differed from the sidebar: "Defer" (tab says "Put aside"), "Prospect Review", "Review prospects", "Coverage Map" | now "Put aside", "Review new leads", "Review new leads", "Coverage map"; one new Bangla row in `lead_r3_bn.csv` |

Not changed (other areas, for the lead): Home (`sales_agent.js`) buttons "Lead Finder (advanced)" and "Prospect Review"; Campaign Studio and Automation Studio buttons "Capture Studio" (the page is now "Signup forms and lists").

## Round 4 status (2026-12-17, erpdev, deployed f75fab1)

| Item | Result |
|---|---|
| LA-025 | pass: the five lists open with their sidebar title and the intro line on the first in-app click, and the ID column stays hidden (the Do-not-contact title seen late in round 3 came from my own earlier test; it shows at once now) |
| LA-026 | pass: Review queue button "Put aside", Find customers and token page button "Review new leads", tab title "Coverage map" |
| Home buttons | fixed: "Lead Finder (advanced)" is now "Find customers", "Prospect Review" is now "Review new leads" (`sales_agent.js`) |
| Studio buttons | fixed: "Capture Studio" is now "Signup forms and lists" on Campaign Studio and Automation Studio |
| Left alone | longer help sentences on Home and Campaign Studio still say "Prospect Review" and "Capture Studio" inside a sentence; they need new Bangla rows, so they are for the owner of those pages |
| New bugs | none |

### Round 4 re-check after a0bd70b (2026-12-18, erpdev)

| Check | Result |
|---|---|
| Home buttons "Find customers", "Review new leads" | Pass (English) |
| Campaign Studio button "Signup forms and lists" | Pass (English) |
| Automation Studio button "Signup forms and lists" | Pass, seen in Bangla ("সাইনআপ ফর্ম ও তালিকা") because the Administrator language was `bn` in a new tab |

Note: a tab opened during this check showed Administrator language `bn` (an older tab still showed `en`). Not changed by this session.
