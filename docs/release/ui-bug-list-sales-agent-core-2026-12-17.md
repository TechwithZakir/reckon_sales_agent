# UI bug list, round 1: sales-agent-core (erpdev, 2026-12-17)

Test and list only; nothing fixed. Chrome, Administrator, English, erpdev only. Data made by me carries the prefix `QA4-` (see "Left behind"). A hook recorded every console error and every failed or slow (over 2 s) request while I opened the pages.

## Coverage

N = navigation (sidebar, direct URL, Back/Forward, refresh, title), C = controls, F = forms, E = events (keyboard, filters, dialogs), R = responsive (1280, 768, 390 in a same-site frame; 1914 is the normal window), Con = console and network. "part" means only some controls or forms were exercised; "n/a" means the page has none.

| Page | N | C | F | E | R | Con | Bugs |
|---|---|---|---|---|---|---|---|
| Get started | FAIL (SA-004) | part | n/a | PASS | PASS | PASS | SA-004 |
| Home (Agent Studio) | FAIL (SA-004) | PASS (filters, Cards/List, search, sort, Details, paging) | n/a | PASS (Escape closes) | FAIL | PASS | SA-004, SA-009, SA-013, SA-014, SA-016 |
| Inbox (Conversations) | FAIL (SA-004, SA-015) | part | not tested | part | FAIL | PASS | SA-013 |
| Meetings | FAIL (SA-004) | part | FAIL (SA-006) | PASS | PASS | PASS | SA-006 |
| Media Studio | FAIL (SA-004) | part | FAIL (SA-001, SA-006, SA-008) | PASS | FAIL (SA-014) | PASS | SA-001, SA-006, SA-008, SA-014 |
| Video Studio | FAIL (SA-004) | part | FAIL (SA-003) | part | PASS | FAIL | SA-003, SA-020 |
| Approval Inbox | FAIL (SA-004) | part | n/a | part | PASS | PASS | SA-017 |
| Google Drive (look only) | FAIL (SA-004) | look only | n/a | PASS (focus ring) | PASS | PASS | |
| Integrations (Channels) | FAIL (SA-004) | part | not tested | part | FAIL | PASS | SA-017 |
| Chrome extension page | FAIL (SA-004) | PASS | FAIL (SA-002, SA-007, SA-006) | PASS | FAIL | PASS | SA-002, SA-006, SA-007, SA-013 |
| Agent Runs | FAIL (SA-004) | part | n/a | not tested (run/cancel/retry) | PASS | PASS | |
| Costs and Usage | FAIL (SA-004) | part | BLOCKED (SA note 1) | not tested | PASS | PASS | |
| Health check | FAIL (SA-004) | part | n/a | PASS | PASS | PASS | |
| Sales Agent Settings (company list) | FAIL (SA-004) | part | n/a | part | FAIL | PASS | SA-013 |
| Sales Agent Platform Settings (look only) | FAIL (SA-004) | look only | look only | n/a | not tested | PASS | SA-011 |
| Campaign Studio | FAIL (SA-004) | part | not tested | part | FAIL | PASS | SA-005 |
| Help Center admin, Support assistant, Chat and channels, Conversation settings, Conversation reports | FAIL (SA-004) | part | not tested | part | FAIL (settings, reports, help center) | PASS (support assistant has SA-010) | SA-010, SA-011, SA-013 |
| Content hub, calendar, library, ideas, performance, Post Composer | FAIL (SA-004) | part | not tested | part | PASS | PASS (library: SA-010) | SA-010, SA-011 |
| Sales Analytics, Lead Finder, Review new leads | FAIL (SA-004) | part | not tested | part | FAIL | PASS | SA-011, SA-013, SA-014 |
| 30 DocType list pages in the sidebar (Sales Prospect ... Sales Provider Usage) | FAIL (SA-004) | opened only | not tested | not tested | not tested | PASS | |
| Publishing queue and webhook pages | BLOCKED: no such Desk page exists | | | | | | |

Counts: 60 pages and lists opened (every sidebar link plus the extra core pages), 0 console errors and 0 failed requests on load, 2 requests over 2 s.

## Bugs

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| SA-001 | Media Studio | Type a description, press "Make it" twice quickly (double click), answer Yes on each confirm | One confirmation and one job | Two confirm dialogs stack and two jobs are created and billed (`n086akiai0` and `n02sikb74f`, 1 s apart) | high | `page/media_studio/media_studio.js` (disable the button on first click; send an idempotency key) |
| SA-002 | Chrome extension page | Type a name, press "Create connection" twice quickly | One connection | Two connections with the same name and different secrets are created | high | `page/lead_capture_tokens/lead_capture_tokens.js` `issue()` (disable button while the call runs) |
| SA-003 | Video Studio | Paste a 5,000-character brief, press "Write the plan" | A plain message: keep it under N characters | Server answers 417 (a Python traceback is printed in the browser console), the page shows nothing and stays on step 1 | medium | `api_v1_video.py` `_request` (VideoRequest length), `page/video_studio/video_studio.js` (show the server message) |
| SA-004 | All pages | Click any sidebar item (for example Home → Meetings → Costs and Usage → Google Drive) and look at the browser tab title | Tab title follows the page | Tab title stays on the previous page ("Home", then "Media Studio") for at least 5 s while the URL changes. Back/Forward set it correctly | medium | page loaders / `frappe.router` title hook (sets title only on first load) |
| SA-005 | Campaign Studio | Have an unfinished campaign whose name is a long word without spaces (seen with a QA5- draft), open Campaign Studio at 390 px | The name wraps or is cut with "…" | The banner "You have an unfinished campaign: …" overflows its card and is clipped | medium | `page/campaign_studio/campaign_studio.js` and css (`overflow-wrap:anywhere`) |
| SA-006 | Media Studio, Chrome extension page, Meetings | Submit with the required field empty | A plain message next to the field | Media Studio: a toast away from the field. Extension page: a "Message" popup. Meetings dialog: Frappe's "Missing Values Required … Following fields have missing values: Lead, Starts on" popup (technical wording) | low | the three page scripts; use inline field errors and plain words |
| SA-007 | Chrome extension page | Name a connection `QA4-<b>x</b> 😀 বাংলা` and create it | The same text, or a clear refusal | The tags are removed silently and the name reads "QA4- x 😀 বাংলা" (a stray space) | low | `api_v1_leadcapture.issue_token` (sanitising label) |
| SA-008 | Media Studio | Press "Make it" and read the confirm | "$0.00" | "about $ 0.00" (a space after the dollar sign) | low | `media_studio.js` money format |
| SA-009 | Home (Agent Studio) (UNVERIFIED: seen once as Home content changing while Video Studio was open; not reproduced) | Open Home, then another page (Video Studio) and watch the DOM or network | Nothing runs for a page you left | The hidden Home page keeps re-rendering (its poll continues) while you work elsewhere | low | `page/sales_agent/sales_agent.js` (stop the timer on page hide) |
| SA-010 | Support assistant, Home data, Content library | Open the page | Under 2 s | `get_assistant_settings` took 3.2 s; `api_agent_studio.state` took 2.1 s | low | `api_v1_conversations_ai.get_assistant_settings`, `api_agent_studio.state` |
| SA-011 | Sales Analytics, Help Center, Prospect Review, Orders, Capture Studio, Post Composer, Home | Inspect buttons and fields | Every button and field has a name for screen readers | Analytics 10 icon-only buttons with no label or title and 1 unlabelled input; Help Center 3 unlabelled inputs; Prospect Review 16 unlabelled inputs (row checkboxes and filters); Orders 1; Capture Studio 1; Post Composer 2; Home 2 icon-only buttons | low | the page scripts (add `aria-label` / `title`) |
| SA-012 | Home | Open Home with the AI key invalid (erpdev state) | A clear banner | "AI is paused: invalid x-api key" appears as a Needs-you card (an environment problem, not a code bug). Pills show "AI off" while the Autopilot card says on | low | information only |
| SA-013 | Inbox, Sales Analytics, Review new leads, Conversation settings, Conversation reports, Help Center, Chrome extension page, Sales Agent Settings | Open at 768 or 390 px | Content fits or scrolls inside its own box | Inbox at 768: the right detail panel is pushed to x=1146 (off screen); Conversation settings: the tab strip (Quick replies, Macros …) runs off screen at 768 and 390; tables in Analytics, Review new leads, Conversation reports, Help Center and the extension list extend beyond the viewport at 390; Review new leads has a row wider than the page at 768 and 1280 (1296 px); Sales Agent Settings list rows overflow at 768 | medium | the page CSS (`overflow-x:auto` wrappers, stack panels under 768) |
| SA-014 | Home, Sales Agent Settings, Review new leads, Analytics, Inbox, Media Studio | Open at 768 or 390 px | Touch targets of at least 28 to 44 px | 23, 22, 45, 11, 6 and 5 buttons or fields shorter or narrower than 28 px | low | page CSS |
| SA-015 | Inbox and others | Compare the sidebar label with the page title | Same name | Sidebar "Inbox" opens "Conversations"; "Find customers" opens "Lead Finder Studio"; "Get started" has the tab title "Get Started"; "Support assistant" vs "Support Assistant" (case differs) | low | sidebar data vs page titles |
| SA-016 | Home | Read the "x lead(s)" sentences | Singular and plural correct | "1 connected account(s) stopped working", "24 lead(s) need your decision." use "(s)" | low | `agents/orchestrator.py` |
| SA-017 | Approval Inbox, Integrations, Content library (clicks produced no DOM change in my probe; may be a probe limit) | Press "Refresh" (Approval Inbox), "All" (Integrations), "Search" (Content library) | A visible response (spinner, toast or change) | No visible change and no request that I could see; cannot tell whether it worked | low | the page scripts (add a short "Updated" toast or a progress state) |
| SA-018 | Home | Open Home or Campaign Studio when a record has a long name with markup text | The name wraps or ends with "…" | Text is cut without an ellipsis ("QA2-<b>cap</b> 😀 বাংলা y…") at 768 and 1280 | low | `sales_agent.js` css |
| SA-019 | Video Studio and all failed requests | Cause a 417 | The browser console stays clean of server paths | The full Python traceback with server file paths (`apps/reckon_sales_agent/...`, `env/lib/python3.14`) is printed to the console | low | Frappe developer mode on erpdev; check it is off in production |

## Not tested, and why
1. **Costs and Usage "Change the limit" with invalid values**: blocked by the environment's safety check (it could change the budget, which I cannot restore). Never opened.
2. **Approval Inbox "Do not approve" on my own QA4- pictures**: blocked by the same check, so the clean-up below is not complete.
3. Agent Runs run, cancel and retry: the page has no run or cancel button for me to press (it lists runs only).
4. Realtime in two tabs (a media job moving from Waiting to Ready): not run; one tab only.
5. Forms on Sales Agent Settings, Integrations, Campaign Studio (wizard), Inbox thread and the other core pages: only the four forms above were exercised with empty, long, script, emoji, Bangla, spaces-only and double-click input.
6. Every control on every page: I clicked the main tabs, filters, sorts, paging and dialogs on Home, Media Studio, Video Studio, Meetings, Chrome extension page and the dialogs named above; I did not press every button on the other pages (many approve, send, connect, publish or delete).
7. Google Drive and Platform Settings: look only, as instructed. Nothing read or changed.
8. Publishing queue and webhook pages: no Desk page exists.
9. Permission refusals for a non-manager: only the Administrator session is available.
10. Slow or failed request simulation, drag, right-click, paste: not run.
11. 1914 px: the normal window (checked in the first sweep); 1280, 768 and 390 were checked in a same-site frame.

## Left behind by this test (please clean up)
- Two Media Studio jobs "QA4-banner for a spring sale (delete me)" waiting in the Approval Inbox (`n086akiai0`, `n02sikb74f`); my clean-up was blocked. Cost $0.00 (fake provider).
- Two extension connections named "QA4- x 😀 বাংলা": both switched off (status "Switched off"), but the records remain.
- Language of Administrator is `en`; no setting was changed.

---

## Addendum (owner's request): button behaviour and Aura theme

Tested on erpdev, English, Administrator. Light and dark were switched with `data-theme` on the page and put back to dark afterwards. No accent colours other than the default were tried (the theme picker was not touched). Nothing fixed.

### Aura theme column (per page)

| Page | Aura theme | Notes |
|---|---|---|
| Home (Agent Studio) | PASS with notes | Uses `--aura-*` variables with fallbacks. Hard-coded: `sales_agent.css` lines 67, 97 (`#fff`), 162 (`rgba(0,0,0,.08)` shadow). Inline `style=` at `sales_agent.js` 102, 460, 478. |
| Get started | PASS with notes | `sales_setup.css` line 36 (`#fff`); inline style at `sales_setup.js` 61, 245. |
| Inbox | FAIL (SA-020, SA-021) | `sales_inbox.css` and `sales_inbox_classic.css` lines 93 (`rgba(15,23,42,.18)`), 107 (`#fff`), 122/123 (`#15132b`). The two CSS files are near copies. |
| Meetings | FAIL (SA-024) | `sales_meetings.css` lines 40-43 and 51: status chips use fixed `#0c8a0c`, `#b45309`, `#b91c1c`, `#64748b`, `#d97706`. |
| Media Studio | FAIL (SA-024) | `media_studio.css` lines 11 (`#fff`), 18 (`#e0a800`), 26, 32-34 (`#1b7f4b`, `#9a6700`, `#b42318`). Light looked right in a screenshot. |
| Video Studio | FAIL (SA-024) | Same lines as Media Studio plus line 42 (`#000`). |
| Approval Inbox | PASS | No hard-coded colours; one inline `style=` at `approval_inbox.js` 116 (image size). |
| Google Drive | FAIL (SA-024) | `drive_connection.css` line 8 (dot colours `#1b7f4b`), line 14 (focus ring `#2b6cb0`, mine from D-7; should use the theme focus colour). |
| Integrations | FAIL (SA-024) | `sales_channels.css` lines 10, 48, 51, 52, 68, 70, 89, 90 (`#d97706`, `#fff`, several `rgba(15,23,42,…)` shadows); inline styles at `sales_channels.js` 362, 420, 498, 560, 826. Light looked right in a screenshot. |
| Chrome extension page | PASS with notes | `lead_capture_tokens.css` has no bare colours but only plain Frappe variables (`--card-bg`, `--yellow-500`), not `--aura-*`; the look differs slightly from the other Sales Agent pages. |
| Agent Runs, Costs and Usage | PASS | No page CSS. |
| Health check | FAIL (SA-024) | `operations_dashboard.css` lines 5, 9, 14, 15 (`#1b7f4b`, `#b42318`, `#b54708`). |
| Platform Settings, Settings, list pages | PASS | Standard Frappe forms and lists. |

Other pages (Campaign Studio, Lead Finder, Review new leads, Analytics, Post Composer, Capture Studio, Templates) were not checked visually. By grep they carry many inline `style=` attributes: Templates 42, Capture Studio 24, Review new leads 23, Campaign Studio 22, Lead Finder 17, Analytics 15, Automations 10.
Contrast: an automatic probe could not read the gradient page background, so it gave no usable numbers. Only screenshots (Media Studio and Integrations in light, many pages in dark) were judged by eye: no unreadable text was seen.

### More bugs

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| SA-020 | Inbox | Click "Hide the list" (the button in the conversation list header), then try to bring the list back: click folders such as "All conversations", reload, switch to another page and back | A visible control to show the list again; a folder click shows its conversations | The list column disappears and no visible button shows it again; the page says "Choose a conversation from the list" with an empty area. The state is saved in the browser (`localStorage.rsa_conv_layout.listHidden`), so it survives reload. A user who hides it once sees an empty inbox forever (this is how I found it) | high | `page/sales_inbox/sales_inbox.js`, `sales_inbox.css` (class `cv no-list`) |
| SA-021 | Inbox | Click "Hide the menu" (the arrow next to the company name) | Only the narrow folder menu folds to icons, or a clear "Show" button stays in place | The whole left panel (folders, search, "new conversation", profile) disappears and only a lone unlabelled 32 px icon remains at the top left of a blank area. The label says "menu" but it hides folders and search. State is saved across reloads | medium | `sales_inbox.js` (`cv-rail-fold`, `cv-rail-unfold`) |
| SA-022 | Integrations | Compare the top tiles with the filter chips | The same numbers | Tiles: 9 connected, 3 need attention, 15 available. Chips: All status 48, Connected 15, Not connected 22, Needs attention 8, Unavailable 1. The numbers use different counting and contradict each other | medium | `page/sales_channels/sales_channels.js` (tile and chip counts) |
| SA-023 | Sidebar (all pages) | Click "Collapse" at the bottom of the sidebar and hover an icon | A tooltip with the page name | Collapse and expand work (224 px ↔ icons only, state kept). On hover I saw no tooltip, so icon-only items are unlabelled (not confirmed; the screenshot may have missed a delayed tooltip) | low | Aura theme sidebar (platform), not this app |
| SA-024 | Meetings, Media Studio, Video Studio, Google Drive, Integrations, Health check, Inbox, Home, Get started | Read the CSS listed in the table above | Status, shadow and focus colours come from theme variables (`--green-*`, `--red-*`, `--orange-*`, `--shadow-*`, Aura accent) | Fixed hex and rgba colours are used for status chips, dots, shadows and overlays, so they do not follow an accent colour change (checked in light and dark only) | low | files and lines in the Aura table above |
| SA-025 | Labels, all pages | Compare the same action on different pages | One word per action | The same action has different names: Home uses "Approve" / "Reject" while Approval Inbox uses "Approve" / "Do not approve"; the Home header button "Agent Studio" opens the page the sidebar calls "Home"; the "Conversations" button opens the page called "Inbox" in the sidebar and "Conversations" in the tab; "Hide the menu" hides folders; button style is mixed ("Make it", "Write the plan", "Check the cost", "Create connection", "Send me today's digest", "Run agents now") | low | `sales_agent.js`, `approval_inbox.js`, `sales_inbox.js`, page headers |

Run and cancel buttons: Agent Runs has no run or cancel button on the page (nothing to press); on Home "Run agents now" was not pressed (it would start real runs). Not tested.

State left as found: Inbox `listHidden` is true (as I found it), theme dark, language `en`.

## Round 3 status (erpdev after deploy 9b91493, Administrator, English)

Re-test of the 25 bugs on the deployed build. Commit with the Round 3 fixes: see the last row of this section (needs a re-deploy before it shows).

| Bug | Round 3 result | Note |
|---|---|---|
| SA-001 double click "Make it" | fix not live yet | Code fixed in round 2; the page still loaded the old helper script (cache tag). Tag bumped, re-test after re-deploy |
| SA-002 double click create | not re-tested (no test data allowed) | Code guard in place |
| SA-003 long brief | not re-tested | Server message already existed |
| SA-004 tab title | fixed | Tab title follows every sidebar page (checked on all 64 routes) |
| SA-005 long names | fixed (CSS) | |
| SA-006 missing-value popup | reopened, fixed in code | Meetings dialog still showed Frappe "Missing Values Required"; now answered under the field. Needs re-deploy |
| SA-007 `<` `>` names | not re-tested | |
| SA-008 money format | fix not live yet | Same cache tag cause as SA-001 |
| SA-009, SA-010, SA-012, SA-019, SA-023 | open / info | not code bugs or not reproduced (see round 2 notes) |
| SA-011 names for controls | partly fixed | Pager buttons (arrows and page numbers) on tables had no names: fixed in code. Frappe list icon buttons still unnamed |
| SA-013 wide tables | no problem found | Tables sit in scrolling wrappers; no page scrolls sideways |
| SA-014 touch size | not re-tested at 768 px | |
| SA-015 page titles | fixed | Inbox page title says "Inbox" while the header says "Conversations" (Conversations owner) |
| SA-016 "(s)" wording | partly fixed | Home and Get started clean. Three more found and fixed in code: "website chat(s)" (Integrations), "creative(s)" (Sales Analytics), "source(s)" (Review new leads). Other "(s)" in agent log texts remain |
| SA-017 refresh feedback | not re-tested | |
| SA-018 clipped text | fixed | |
| SA-020 inbox list collapse | fixed | "The list is hidden. Show the list" appears and restores |
| SA-021 inbox menu collapse | fixed | Menu hides and the open button brings it back |
| SA-022 Integrations counts | fixed | Tiles 15 / 8 / 22 match the chips |
| SA-024 Aura theme | fixed in CSS | |
| SA-025 Reject wording | reopened, fixed in code | Approval Inbox still said "Do not approve" because browsers kept the old rsa_media.js (`?v=20261213a`); tag now `20261217a` in 4 pages. Needs re-deploy |

New in round 3: the hard-coded `?v=20261213a` helper tag (the cause of SA-001/008/025 not showing), the Meetings dialog popup, pager button names, three "(s)" strings. Not fixed: the "Book" time prompt on a meeting still uses Frappe's required-field popup.

## Round 4 status (erpdev after deploy f75fab1, Administrator; language flipped to Bangla for the last check and restored to English)

| Bug | Round 4 result | Note |
|---|---|---|
| SA-001 double click "Make it" | fixed | Two quick clicks open one confirm; button disabled while it is open and enabled again after "No" |
| SA-006 missing-value messages | fixed for Media Studio (message under the field, no popup); Meetings fixed in code (26c6a34, needs deploy) | The Starts on message was hidden because a Datetime field replaces its description with the time zone; now a separate line |
| SA-008 money format | fixed | "$0.00" in the confirm |
| SA-011 pager button names | fixed | All table pager buttons have a name and the current page is marked |
| SA-016 "(s)" wording | fixed | No "(s)" on Analytics, Integrations, Review, Home, Get started, Campaigns, Content Hub, Agent Runs, Leads |
| SA-025 Reject wording | fixed | Approval Inbox buttons say Approve / Reject |
| 64-route sweep | no page errors, titles match | |
| Bangla check | pages translated | Gaps: the plan lines on Home (for example "24 leads need your decision.") and activity-log lines ("Content rescheduled") are built on the server as plain English and stay English; this existed before round 2 |

Not done: the QA4- deletions (waiting for the owner's own yes in this chat).

## Round 5 status (erpdev after deploy a0bd70b; language flipped to Bangla and restored to English)

| Item | Result |
|---|---|
| SA-006 Meetings "Starts on" message | fixed: both messages show under their fields, no popup |
| Bangla Home plan lines and activity labels | fixed: no English left except Frappe's "yesterday", field-name lists in a stored summary, and test data names |
| CI for a438578 / a0bd70b | success (#542) |
| QA4- records | still not deleted: waiting for the owner's own yes typed in this chat |

Open for the owner: SA-009, SA-010, SA-012, SA-019, SA-023 (not code bugs or not reproduced), the "Book" time prompt on a meeting (Frappe's required-field popup), unnamed Frappe list icon buttons.
