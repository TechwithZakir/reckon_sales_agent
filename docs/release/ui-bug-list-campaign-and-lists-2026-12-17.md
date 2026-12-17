# UI bug list: campaign and lists (Round 1, test only)

Tested 2026-12-17 (re-run with the owner addendum: language read as `en`, theme toggled dark and light, hard-coded CSS audited) on erpdev.reckon.tech as Administrator, with a Chrome tab driven by script plus screenshots. Nothing was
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

| Page | Nav | Controls | Forms | Events | Responsive | Console | Aura theme |
|---|---|---|---|---|---|---|---|
| Campaign Studio (Overview, Campaigns, Audiences, Recipients, Copilot tabs) | PASS | PART | FAIL (CL-001, CL-002) | PART | PART (CL-010) | PASS  PART (CL-020, CL-022) |
| New campaign wizard (steps 1-2 only; launch not pressed) | PASS | PART | FAIL (CL-001, CL-003) | NT | NT | PASS  PART (CL-020, CL-023) |
| Capture Studio (Forms, Segments, Import, Clean list, Developers) | PASS | PART | FAIL (CL-002, CL-004, CL-005) | NT | PART (CL-009) | PASS  PART (CL-020, CL-021) |
| Automation Studio (list, New automation, editor opened; Switch on not pressed) | PASS | PART | FAIL (CL-006) | NT | PASS | PASS  PART (CL-020, CL-024) |
| Message templates (list, New template, editor opened) | PASS | PART | PART (CL-006, CL-011) | NT | PASS | PASS  FAIL (CL-019, CL-021) |
| Get started (sales-setup) | PASS | PART (CL-012) | NT | NT | PASS | PASS  PART (CL-020) |
| Messages sent (Sales Outreach Message) list and new form | PASS | NT | PART | NT | NT | PASS  PASS (stock Frappe) |
| Do-not-contact list (Sales Suppression Entry) | PASS | NT | PART | NT | NT | PASS  PASS (stock Frappe) |
| Signup forms (list), Segments, Audiences, Campaigns (list), People in campaigns | PASS | NT | PART | NT | PART (CL-009) | PASS  PASS (stock Frappe) |
| Message activity (Sales Communication Event) | PASS | NT | FAIL (CL-007) | NT | NT | PASS  PASS (stock Frappe) |
| AI campaign advice, Your business profile, Market briefs, Who to target | PASS | NT | PART | NT | NT | PASS  PASS (stock Frappe) |
| Lead searches, Research reports, Lead scores | PASS | NT | PART | NT | NT | PASS  PASS (stock Frappe) |
| Background tasks (Sales Discovery Job) | PASS | NT | FAIL (CL-007) | NT | NT | PASS  PASS (stock Frappe) |
| Facts the AI may use, Social posts, Social accounts, Scoring rules, Lead source settings | PASS | NT | PART | NT | NT | PASS  PASS (stock Frappe) |
| Usage and limits, Activity log, Settings | PASS | NT | NT | NT | NT | PASS  PASS (stock Frappe) |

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
| CL-019 | Message templates (all of `sales_templates.css`) | Compare with Campaign Studio in dark and light | Same Aura look | Own palette in `.tb`: hard-coded `#121733`, `#3451D1`, `#C2410C`, `#FFF3EA`, `#166534`, `#DCFCE7`, `#854D0E`, `#FEF3C7`, `#B91C1C` (lines 4 and 7) and about 35 rules with literal hex or rgb (lines 23, 24, 27, 28, 39, 45 to 53, 58, 75 to 80, 89 to 94, 99 to 130). The primary button is flat blue (`--tb-accent`) while the studios use the Aura gradient button; the page has its own header strip and pill filters | medium | `page/sales_templates/sales_templates.css`, `sales_templates.js` (inline hex at lines 754, 759, 801, 804) |
| CL-020 | Campaign, Capture, Automation Studio and Get started CSS | Read the files | Status colours and accents from Aura or Frappe variables (`--aura-accent`, `--aura-ok-bg`, `--aura-bad-bg`, `--aura-warn-bg`, `--green-600` and so on) | Local variables with fixed hex: `campaign_studio.css` line 8 (`--cst-ok #0ca30c`, `--cst-bad`, `--cst-warn`, `--cst-hot`...) and literal `#fff` at 27, 28, 71; `capture_studio.css` line 8 and literal at 41; `automation_studio.css` lines 9, 10 (node colours) and literal at 39, 40, 44, 51 (`rgba` shadows, `#fff`); `sales_setup.css` lines 9, 10 and literal at 36. Accent defaults to the Aura variable, but the status colours do not follow the theme | low | the four `.css` files named |
| CL-021 | Capture Studio and Message templates scripts | Search the JS | No colours or font sizes in script | `capture_studio.js` line 7 injects a `<style>`; lines 38 and 239 hard-code `#4f46e5`, `#0ca30c`, `#d97706`; about 24 inline `style=` attributes in Capture Studio, 22 in Campaign Studio, 10 in Automation Studio, 42 in Message templates; `font-size: Npx` is used about 26, 16, 23, 35 and 17 times in the five CSS files instead of the theme scale | low | `capture_studio.js`, `campaign_studio.js`, `automation_studio.js`, `sales_templates.js` |
| CL-022 | Campaign Studio, Overview, Autopilot panel | Click Change | A clear control | "Change" is a bare link-styled button with no label saying what changes | low | `campaign_studio.js` |
| CL-023 | New campaign wizard | Use keyboard: Tab to the step list and "All campaigns" | Steps and the back link reachable and operable | The four step markers are non-focusable list items; clicking step 4 does nothing; "All campaigns" is an anchor with no href so it cannot be tabbed to or opened with Enter | medium | `campaign_studio.js`, `campaign_studio.css` |
| CL-024 | Automation editor | Look at the top-left arrow; open Add a step and press Escape | A labelled back button; Escape closes the dialog | The back button (arrow) has no accessible name or tooltip; the "Add a step" dialog stayed open after Escape (seen once) | medium | `automation_studio.js` |
| CL-025 | New campaign wizard | Leave a draft, then open New campaign again | A fresh draft or a clear "continue draft" choice | The wizard reopens at step 2 with the old draft without saying so | low | `campaign_studio.js` |
| CL-026 | Capture Studio, Clean list | Read the panel header | Plain words | "22 addresses · Built-in only" is unclear to a business user | low | `capture_studio.js` |

## Light and dark theme check (done)

Campaign Studio Overview, Capture Studio (Clean list) and Message templates were looked at in dark and in light (the theme
attribute was switched on the page only, not saved). Text, cards and borders follow the theme on all three; no unreadable text
was found. The automation editor and the other tabs were checked in dark only. No accent colour other than the default was tried.

## Button behaviour checked this round

Automation editor: zoom out, zoom in, Fit, Layout, Numbers and the four side tabs all worked; Switch on was not pressed.
Campaign wizard: Back, Start over and Next work; the step markers do not (CL-023). Frappe list view (Sales Campaign): sort
toggle, filter box and row selection work. The collapse-panel style problem the owner described was not found on these pages.

## Not tested and why

- Anything that sends or launches (campaign launch step, Switch on, New webhook, Read my website, Check addresses): blocked by the rules.
- Steps 3 and 4 of the New campaign wizard (content, schedule and review): the review step offers the launch button, so it was not reached.
- Keyboard, focus ring, right-click, drag, paste, two-tab realtime updates, slow or failed request behaviour, contrast, Back and Forward: not covered in this pass.
- List view filters, sort, paging, bulk actions, duplicate, attachments and comments, report views: not covered.
- 768 px and 1280 px: measured only (no page-level sideways scroll found); not looked at.
- Permissions with missing data or refused actions: not covered.

## Counts

Pages and views touched: 5 studio pages in depth, 23 list views and 21 new forms probed, about 50 pages in total.
Bugs: 0 blocker, 1 high, 9 medium, 16 low (26 in total). No console errors or failed requests were seen on any page tested.

## Round 3 status (erpdev after deploy of 9b91493, Administrator, English)

Re-tested in the browser on 2026-12-17: Campaign Studio (wizard, audience dialog), Capture Studio (form, segment, clean list), Automation Studio, Message templates, Get started. Every QA5- record was deleted afterwards.

| Bug | Round 3 status | Evidence |
|---|---|---|
| CL-001 | Fixed | Empty name at step 1 and empty/spaces audience name: inline "Give the campaign/audience a name.", field focused, no pop-up |
| CL-002 | Fixed | Triple click on Save audience, Save form, Save segment, Create automation, Create template: exactly one record each |
| CL-003 | Fixed | Name box has `maxlength=140` |
| CL-004 | Fixed | Inline "Give the form a name." |
| CL-005 | Fixed | Inline "Give the segment a name." |
| CL-006 | Fixed | Inline "Give the automation a name." and "Give the template a name."; no stock box |
| CL-007 | Reopened, fixed in the next push | A blank API insert still created a record: the Select field always holds a first option, so the empty-type check never fired. Now a blank save from the desk form is refused unless a campaign, person, message or reference is set (tests added). Needs a re-deploy |
| CL-008 | Not fixed (lead-owned) | Stock list empty states; sidebar and list settings are lead-owned |
| CL-009 | Fixed | At 390 px every element past the edge sits inside a scrolling strip (tabs, tables); no unclipped overflow |
| CL-010 | Fixed | Same check |
| CL-011 | Fixed | Template created, editor opened with no stale box |
| CL-012 | Not a bug | All six step headers open when clicked (the first run used stale buttons) |
| CL-013 | Not fixed | Frappe default title for unsaved documents |
| CL-014 | Not fixed (lead edit) | Record name still random (`hnkbq7ah28`). Edit: in `sales_message_template.json` set `"autoname": "format:TPL-{#####}"` |
| CL-015 | Fixed | Funnel bars sit in `.cst-track` beside their numbers |
| CL-016 | Fixed | Placeholder colour readable on dark |
| CL-017 | Fixed | Separate empty states (no templates / no match) |
| CL-018 | Not fixed (lead-owned) | Sidebar items still open the desk lists |
| CL-019 | Fixed | Message templates CSS has no hex; palette is Aura variables |
| CL-020 | Fixed | No hex in the four stylesheets |
| CL-021 | Partly fixed | No hex and no static `style=` left; only data-driven ones (widths, positions). `font-size: Npx` is still used in the five stylesheets (theme scale not adopted) |
| CL-022 | Fixed | Button reads "Change autopilot settings" |
| CL-023 | Fixed | Steps are buttons (earlier ones clickable), "All campaigns" has an href and role |
| CL-024 | Fixed | Back arrow titled "Back to all automations"; Add a step closes on Escape |
| CL-025 | Fixed | List shows "You have an unfinished campaign"; wizard says "Continuing your unfinished campaign" |
| CL-026 | Fixed | "19 addresses · Basic checks only" |

New this round: none beyond the CL-007 reopening. Wizard Next with no audience or template showed only a toast; it is now anchored inline on the empty box.

Counts after Round 3: 19 fixed, 1 partly fixed (CL-021), 1 not a bug (CL-012), 1 reopened and fixed pending deploy (CL-007), 4 open (CL-008, CL-013, CL-014, CL-018; all need a lead edit or are a Frappe default).

## Round 4 status (erpdev after deploy of f75fab1, Administrator, English, dark and light)

| Item | Round 4 status | Evidence |
|---|---|---|
| CL-007 | Fixed | A blank save through the desk form command is refused for Sales Communication Event ("needs a campaign, person or message") and Sales Discovery Job ("needs a campaign or a reference"). Service-side inserts still work, as intended |
| CL-014 | Fixed | New template was named `TPL-01612` (readable, TPL- series); deleted afterwards |
| Wizard inline message | Fixed | Step 2 Next with no audience shows "Choose who should receive it." inline under the empty box |
| Light theme | Pass | Campaign Studio, Message templates (empty state), Capture Studio, Automation Studio, Get started: no text under 3:1 contrast (the only hits were gradient primary buttons, white on purple, which the scan cannot read); layout unchanged from dark |
| CL-008, CL-013, CL-018 | Open, lead-owned | unchanged |
| CL-021 | Partly fixed | only `font-size: Npx` remains |

No new bugs. Counts after Round 4: 21 fixed, 1 partly fixed (CL-021), 1 not a bug (CL-012), 3 open and lead-owned (CL-008, CL-013, CL-018). All QA5- records deleted; the light theme was checked by setting the page attribute only (user theme not changed).
