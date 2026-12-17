# UI bug list: campaign and lists (Round 1, test only)

Tested 2026-12-17 on erpdev.reckon.tech as Administrator, with a Chrome tab driven by script plus screenshots. Nothing was
sent: no send, launch, start or "Switch on" button was pressed. All QA records (QA5- names and the blank records the tests
created) were deleted afterwards.

**Read this first: coverage is partial.** This pass was not an exhaustive click-through of every control. What was done:
every page in the area opened (sidebar click and direct URL), 23 list views and 21 "new" forms probed for console errors,
failed or slow requests and empty-save behaviour, and the five studio pages exercised in depth only where stated.
Not done: keyboard order and focus ring review, right-click, drag, paste, two-tab realtime, slow/failed request simulation,
list-view bulk actions, filters, sort, duplicate, attachments, comments, report views, contrast checks, Back/Forward,
and visual checks at 768 and 390 px (widths were measured with same-site frames, not looked at). The window cannot be resized
(Chrome kept it at 583 px), so frames were used. The UI language of the session was Bangla at first and English on a fresh
load; tests ran in English and the language was not switched.

## Coverage table

Legend: PASS, FAIL, PART (partly tested), NT (not tested).

| Page | Nav | Controls | Forms | Events | Responsive | Console |
|---|---|---|---|---|---|---|
| Campaign Studio (Overview, Campaigns, Audiences, Recipients, Copilot tabs) | PASS | PART | FAIL (CL-001, CL-002) | PART | PART (CL-010) | PASS |
| New campaign wizard (steps 1-2 only; launch not pressed) | PASS | PART | FAIL (CL-001, CL-003) | NT | NT | PASS |
| Capture Studio (Forms, Segments, Import, Clean list, Developers) | PASS | PART | FAIL (CL-002, CL-004, CL-005) | NT | PART (CL-009) | PASS |
| Automation Studio (list, New automation, editor opened; Switch on not pressed) | PASS | PART | FAIL (CL-006) | NT | PASS | PASS |
| Message templates (list, New template, editor opened) | PASS | PART | PART (CL-006, CL-011) | NT | PASS | PASS |
| Get started (sales-setup) | PASS | PART (CL-012) | NT | NT | PASS | PASS |
| Messages sent (Sales Outreach Message) list and new form | PASS | NT | PART | NT | NT | PASS |
| Do-not-contact list (Sales Suppression Entry) | PASS | NT | PART | NT | NT | PASS |
| Signup forms (list), Segments, Audiences, Campaigns (list), People in campaigns | PASS | NT | PART | NT | PART (CL-009) | PASS |
| Message activity (Sales Communication Event) | PASS | NT | FAIL (CL-007) | NT | NT | PASS |
| AI campaign advice, Your business profile, Market briefs, Who to target | PASS | NT | PART | NT | NT | PASS |
| Lead searches, Research reports, Lead scores | PASS | NT | PART | NT | NT | PASS |
| Background tasks (Sales Discovery Job) | PASS | NT | FAIL (CL-007) | NT | NT | PASS |
| Facts the AI may use, Social posts, Social accounts, Scoring rules, Lead source settings | PASS | NT | PART | NT | NT | PASS |
| Usage and limits, Activity log, Settings | PASS | NT | NT | NT | NT | PASS |

"PART" for forms on the plain Frappe doctypes means: the new form opened, saving empty was tried, no console error and no
failed request occurred. Required fields found: Outreach Message (company, campaign, member, subject, body); Suppression
Entry (value); Capture Form (form name); Segment (name); Audience (name, type); Campaign (name, steps); Campaign Member
(campaign); Campaign Insight (campaign); Business Profile (business name); Market Brief (business profile); Targeting
Profile (profile name); Discovery Campaign (name, connector); Research Report and Qualification (prospect); Knowledge Item
(title, category, content); Social Post (title); Social Account (name, platform, account id, access token); Scoring rules
(profile name); Source Connector (name, type).

## Bug table

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| CL-001 | Campaign Studio, New campaign, Audience dialog | Click Next with no name (step 1) or with no audience (step 2); Save audience with empty or spaces-only name | Plain message next to the field, focus moved to it | A blocking modal titled "Message" opens; nothing is highlighted and focus is not moved to the field | medium | `page/campaign_studio/campaign_studio.js` |
| CL-002 | Campaign Studio and Capture Studio, any Save or Create button | Double-click "Save audience" (and "Save" on a signup form and on a segment) with a valid name | One record | Two identical records are created (AUD-01593/01594, FORM-01597/01598, SEG-01599/01600). "New automation" and "New template" are fine | high | `campaign_studio.js`, `capture_studio.js` (disable the button on first click) |
| CL-003 | Campaign Studio, New campaign step 1 | Enter a 200+ character name with `<b>x</b>` and an emoji, click Next | A length limit message or a limit on the box | Accepted without limit at step 1 (the later save was not run, so the limit is unknown); script text is shown literally (good) | low | `campaign_studio.js` |
| CL-004 | Capture Studio, New form | Click Save with the Form name empty | Plain message "Give the form a name" next to the field | Modal "Error: Value missing for Sales Capture Form: Form name" (technical wording, internal doctype name) | medium | `capture_studio.js` |
| CL-005 | Capture Studio, New segment | Click Save with the Segment name empty | Same as CL-004 | Modal "Error: Value missing for Sales Segment: Segment name" | medium | `capture_studio.js` |
| CL-006 | Automation Studio, New automation; Message templates, New template | Click Create with the Name empty | Plain inline message as in the Campaign wizard | Frappe's stock "Missing Values Required / Following fields have missing values" box; wording differs from the other pages | low | `automation_studio.js`, `sales_templates.js` |
| CL-007 | Message activity (Sales Communication Event) and Background tasks (Sales Discovery Job), new form | Open New, change nothing, Save | Refused (an event with no type, person or message is meaningless) | Saves successfully with only the company; blank records ivi9bm5uuf and SDJ-001589 were created (deleted afterwards). These doctypes should not be creatable by hand | medium | doctype JSON `sales_communication_event`, `sales_discovery_job` (`in_create`, permissions) |
| CL-008 | Business-user lists (all the plain doctype pages) | Open any list with no records, for example Segments, Audiences, Capture Forms, Outreach Messages | An empty state in plain language with the next step (as in Automation Studio) | Stock Frappe "No Sales Segment created / Create your first Sales Segment" with a Create button that opens the raw doctype form; raw field names and internal doctype wording | medium | `workspace_sidebar/sales_agent.json`, list settings; owner rule says business users should land on purpose-built pages |
| CL-009 | Capture Studio and Campaigns (list) at 390 px | Open at 390 px width | Nothing wider than the screen | 21 elements (Capture Studio) and 17 (Campaigns list) extend past the 390 px edge; the page itself does not scroll sideways. Needs a visual check | medium | `capture_studio.css`, list view |
| CL-010 | Campaign Studio at 390 px | Open at 390 px width | No overflow | 1 element extends past the edge (not identified) | low | `campaign_studio.css` |
| CL-011 | Message templates | Create a template, then the editor opens | Editor opens clean | A "Missing Values Required" box from the earlier empty attempt was still on screen over the editor (seen once; may be caused by the quick double click) | low | `sales_templates.js` |
| CL-012 | Get started | Click the headers of steps 2 to 6 ("Your market" ... "Autopilot") | The clicked step opens | The panel of "Your business" stayed open; no step switched (scripted clicks; needs a manual check) | low | `sales_setup.js` |
| CL-013 | Any new Frappe form of the doctype lists | Open a new form | Tab title "New Sales Segment" | The tab title includes an internal id, for example "New Sales Suppression Entry - new-sales-suppression-entry-mrksoqmprt" | low | Frappe default; set `title_field` or `autoname` |
| CL-014 | Message templates | Create a template | A readable address | Record name is a random string (o2chbjsbde) shown in the URL | low | `sales_message_template` autoname |
| CL-015 | Campaign Studio, Overview | Read the funnel panel | Numbers beside their bars | Row labels, one small bar dot and the numbers are far apart; layout looks unfinished when all values are 0 | low | `campaign_studio.css` |
| CL-016 | Campaign Studio, New campaign step 1 and New audience | Look at the Name box | Readable hint text | Placeholder text is very low contrast on the dark theme | low | `campaign_studio.css` / Aura theme |
| CL-017 | Message templates | Open the page with no templates | Empty state that says how to start | "No templates match." (reads like a filter result, no next step) | low | `sales_templates.js` |
| CL-018 | Sidebar | Open Advanced items (Segments, Audiences, Campaigns (list), and so on) | Purpose-built pages | They open the default Frappe list and form views (see CL-008). Pages still on desk forms: Signup forms (list), Segments, Audiences, Campaigns (list), People in campaigns, Message activity, AI campaign advice, Your business profile, Market briefs, Who to target, Lead searches, Research reports, Lead scores, Background tasks, Facts the AI may use, Social posts, Social accounts, Scoring rules, Lead source settings, Usage and limits, Activity log, Messages sent, Do-not-contact list | medium | `workspace_sidebar/sales_agent.json` (lead-owned) |

## Not tested and why

- Anything that sends or launches (campaign launch step, Switch on, New webhook, Read my website, Check addresses): blocked by the rules.
- Steps 3 and 4 of the New campaign wizard (content, schedule and review): the review step offers the launch button, so it was not reached.
- Keyboard, focus ring, right-click, drag, paste, two-tab realtime updates, slow or failed request behaviour, contrast, Back and Forward: not covered in this pass.
- List view filters, sort, paging, bulk actions, duplicate, attachments and comments, report views: not covered.
- 768 px and 1280 px: measured only (no page-level sideways scroll found); not looked at.
- Permissions with missing data or refused actions: not covered.

## Counts

Pages and views touched: 5 studio pages in depth, 23 list views and 21 new forms probed, about 50 pages in total.
Bugs: 0 blocker, 1 high, 7 medium, 10 low (18 in total). No console errors or failed requests were seen on any page tested.
