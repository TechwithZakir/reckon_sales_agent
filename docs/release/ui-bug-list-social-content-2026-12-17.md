# UI bug list, Social Content area, round 1 (test and list only)

Date: 2026-12-17. Site: erpdev.reckon.tech (sandbox) as Administrator, English. Nothing fixed in this round.
Tester: Social Content QA side session. Test records were named `QA2-` (see "Clean-up" at the end).

## Coverage

Navigation = sidebar, direct URL, link from another page, Back, refresh, title, sidebar item.
The 1914 / 1280 px columns were only looked at in the main window (about 1920 px). 768 and 390 px were measured in same-site frames.

| Page | Date | Navigation | Controls | Forms | Events | Responsive | Console | Aura theme |
|---|---|---|---|---|---|---|---|---|
| Content Hub | 2026-12-17 | FAIL (SC-001, SC-003) | PASS | n/a | PASS | PASS (390, 768) | PASS | FAIL (SC-025, SC-026, SC-028) |
| Content Calendar | 2026-12-17 | FAIL (SC-001, SC-002) | PASS | PASS (move dialog) | PASS (Enter dialog, move) | PASS (390, 768) | PASS | FAIL (SC-025, SC-027) |
| Post Composer | 2026-12-17 | FAIL (SC-001) | PASS | FAIL (SC-008, SC-009, SC-011) | PASS (double Save gave one post) | PASS (390, 768) | PASS | FAIL (SC-010, SC-023, SC-025, SC-026) |
| Content Library | 2026-12-17 | FAIL (SC-001) | PASS | FAIL (SC-004, SC-005, SC-008) | PASS | PASS (390) | PASS | FAIL (SC-025, SC-026) |
| Content Ideas | 2026-12-17 | FAIL (SC-001) | PASS | FAIL (SC-006, SC-008) | PASS | PASS (390) | PASS | PASS in light and dark; inline style only (SC-026) |
| Performance | 2026-12-17 | FAIL (SC-001) | PASS | PASS (import dialog) | PASS | PASS (390) | PASS | FAIL (SC-025, SC-026) |
| Social accounts list + form + new form | 2026-12-17 | PASS | PASS | PASS (required-field list) | not tested | PASS (list scrolls inside its box) | PASS | FAIL (SC-017) |
| Social posts list + form | 2026-12-17 | PASS | PASS (look only) | not tested | not tested | not tested | PASS | PASS (stock Frappe look) |
| Integrations, social items (9 cards) | 2026-12-17 | PASS | PASS (look only) | not tested (secrets) | not tested | PASS (390) | PASS | PASS (stock Aura look) |

## Bugs

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| SC-001 | All six Content pages | Open Content Hub, then press Calendar, Library, Ideas or Post Composer (any move inside the app). Read the browser tab title. | Tab title names the page you are on. | Tab title stays on the page you came from, for example Post Composer while on Calendar. Only a refresh or a direct URL shows the right one. | medium | `public/js/content/*` and the six `content_*.js` page files (title set only on first load, not on each show) |
| SC-002 | Calendar to Post Composer | Open the Post Composer once, go to the Calendar, press + on a day (for example 5 Dec). | Composer opens with that day filled in "Go out on". | Address becomes `content-studio?planned_date=2026-12-05` but "Go out on" is empty. The same URL after a refresh fills it. | medium | `content_studio/content_studio.js` (reads `planned_date` only on first load) |
| SC-003 | Content Hub | Hub shows "2 Did not go out". Press that tile. | A list of the two posts that did not go out. | Opens the Calendar, which shows nothing for them (the two are Failed Social posts with no date). Dead end. | medium | `content_hub.js`, `content_studio/calendar.py` |
| SC-004 | Content Library | Save a caption named `QA2-<b>cap</b>`. The card shows the text as typed. Press Delete on it. | The confirm box shows the name exactly as typed. | The confirm box reads the name as HTML: the tags vanish (`QA2-cap`). Names are put into the box without escaping, so stored text can inject markup. | high | `public/js/content/content_views.js` / `content_library.js` (`frappe.confirm` message not escaped) |
| SC-005 | Post Composer, "Save this caption" box | Type a name, double click Save. | One library entry. | Two identical entries are created. | medium | `content_studio.js` `saveToLibrary` (button not locked while saving) |
| SC-006 | Content Ideas, "Add my own idea" | Type an idea, double click Save idea. | One idea. | Two identical ideas are created. | medium | `content_ideas.js` (button not locked while saving) |
| SC-007 | Content Library | Save a caption whose name is 300 letters with no spaces. | Name wraps or is cut with "...". | Name is cut off at the card edge with no sign it is longer. | low | `content_views.js` / library card CSS |
| SC-008 | Library save box, Ideas box, Composer | Press Save with the name empty or only spaces. | Short plain message next to the field. | A stock Frappe box "Missing Values Required. Following fields have missing values: Give it a name" (Composer: a separate "Message" box). Not next to the field and not the plain wording of docs/plain-language-ui.md. | low | `content_studio.js`, `content_ideas.js` (use `frappe.ui.Dialog` mandatory check) |
| SC-009 | Post Composer | Set "Go out on" to 2020-01-01 09:00 and Save. | A plain warning that the time has passed, or refusal. | Saved without any warning. | low | `content_studio/plan.py`, `content_studio.js` |
| SC-010 | Post Composer, "How it will look" | Type a post and look at the preview card. | Readable text (root cause SC-025). | Card is white with very pale text ("Your words appear here as you type", the title line). Low contrast, hard to read in the dark theme. | low | content studio preview CSS (`content_studio.js`) |
| SC-011 | Post Composer | Save a post with words. Look at "Send for approval". | A hint on why it is greyed (for example "Check tone and facts first"). | Button is greyed with no hint and no tooltip. | low | `content_studio.js` |
| SC-012 | Post Composer, Cancel this post | Press "Cancel this post". | A clear way to keep the post ("Keep it"). | Box has only one button, named the same as the action, and a close X. Escape keeps the post. | low | `content_studio.js` (`frappe.confirm` secondary button hidden) |
| SC-013 | Content Hub | Open the Hub and watch requests. | One request for the summary. | `hub_summary` is asked twice at the same moment. | low | `content_hub.js` |
| SC-014 | Social accounts and Social posts | Open them from the sidebar ("Social accounts", "Social posts"). | Same names in sidebar, title and button. | Title and breadcrumb say "Sales Social Account" / "Sales Social Post"; button says "Add Sales Social Account". Technical names, not plain language. | low | DocType labels in `sales_social_account.json`, `sales_social_post.json` (shared DocType JSON: lead-owned) |
| SC-015 | Social post form | Open any Social post. Look at the Image field. | Pictures come only from Google Drive. | Image is a Frappe "Attach Image" field with the hint "Must be a public file: Facebook and Instagram fetch it by URL". This stores media in Frappe files, against the Drive-only rule, and asks for a public file. | medium | `sales_social_post.json` (`image` field); lead-owned file |
| SC-016 | Social account form | Open the Facebook account. | Plain words. | The top banner talks about "long-lived Page access token", "w_organization_social". "Last Check/Last Error" show a raw provider message "(#200) Provide valid app ID". The Hub says plainly "Reconnect needed". | low | `sales_social_account.json` descriptions, `social_account` check text |
| SC-017 | Social account form | Look at the Access Token box. | Same dark style as other fields. | Bright grey block, out of place in the dark theme. | low | Aura theme CSS for masked Password fields |
| SC-018 | Content Hub vs Integrations | Hub row for Instagram reads "You post this one by hand" while Integrations says Instagram is Connected and the account is enabled. | The two screens agree. | They disagree (needs a check of the rule that decides "by hand"). | medium | `content_studio/frappe_ports.py` `accounts()`, `api_v1_content.py` |
| SC-019 | Content Library | Open Everything. | Pictures have readable names. | Names are file names like `media-tfvhq2itn7-r1.png`. | low | `content_studio/library.py` |
| SC-020 | Integrations, Social publishing card | Open the card. | A state that fits a settings card. | It carries a "Not connected" badge although it only holds API version settings. | low | `channels` catalogue in `api_channels.py` |
| SC-021 | Post Composer | Change only "Go out on" (valid new date) and press Save. | The same "Saved." message as other saves. | No message appeared in the 2.4 s watched (value was saved). Not fully confirmed. | low | `content_studio.js` |
| SC-022 | All pages | Load the six pages in one session. | Every request under 2 s. | Three requests took 3.6 s, 4.4 s and 5.9 s (the tool hides the address, probably static files or the first load). Content API calls themselves were about 130 ms. | low | to find: check the browser Network tab for the slow files |

| SC-023 | Post Composer, "Where will it go?" | Press Tab until a channel (Facebook, Instagram...) is focused. | A visible focus ring on the channel chip. | The real checkbox is hidden (1 px, opacity 0) and the chip draws no outline or shadow when focused, so a keyboard user cannot see where they are. The rule at `content.css:54` covers buttons, links and inputs but not `label:focus-within`. | medium | `content.css:54`, `content_studio.js:179` |
| SC-024 | Post Composer, "Where will it go?" | Focus a channel chip, press Space. | Channel toggles and focus stays on it. | Channel toggles but keyboard focus is lost (the page redraws), so the next Tab starts from the top. | low | `content_studio.js` (redraw after toggle; keep focus) |
| SC-025 | Hub, Calendar, Library, Performance, Composer | Switch to the dark theme. Look at Hub channel badges, Performance notes ("Based on general patterns"), Composer "How it will look" card, Library thumbnails. | Colours follow the theme in light and dark. | `content.css` has no dark rules and hard-codes light colours: badges and notes stay pale yellow, blue and green with dark text; the preview phone is white. Hard-coded colours at `content.css` lines 12 (#f59e0b), 13-17 (badge and note colours), 19, 22, 47, 52 (#f3f4f6 picture boxes), 30 and 32 and 41 (#2563eb), 33-35 (chip colours), 43, 46, 49 (#fff, #6b7280, #e5e7eb), 53 (#f59e0b), 63 (#e5e7eb). The Aura guide (`skills/conversations-ui.md` rule 4) says colours come from `--aura-*` tokens and dark is token overrides only; this file uses Frappe fallbacks (`var(--card-bg, #fff)`) and ignores `--aura-*`. | medium | `reckon_sales_agent/public/css/content.css` |
| SC-026 | Hub, Ideas, Library, Performance, Composer | Read the page scripts. | No one-off inline styles. | Inline `style=` attributes: `content_hub.js:52`, `content_ideas.js:47`, `content_library.js:53`, `content_performance.js:45`, `content_studio.js:162, 170, 172, 174, 179, 185, 222`, `content_views.js:44` (the meter width at `content_views.js:96` is dynamic and fine). | low | the files listed; move to classes in `content.css` |
| SC-027 | Calendar, Composer | Pick another Aura accent colour. | Today's border, the + buttons and selected tabs follow the accent. | They use fixed blue `#2563eb` (`content.css:30, 32, 41`), so they cannot follow the accent. Fixed `px` font sizes at `content.css` lines 3, 4, 11, 13, 16, 23, 28, 31, 32, 42, 44, 45, 49, 53, 62 instead of theme sizes. (Accent switch itself not tried, see "Not tested".) | low | `content.css` |
| SC-028 | All Content pages | Compare the wording of the same page in the sidebar, the page-top buttons, the page heading and the Hub. | One name per page, one capitalisation style. | Page names differ: "Content Ideas" (sidebar) / "Ideas" (top button) / "Ideas for your posts" (heading); "Performance" / "How your posts did"; "Post Composer" / "Write one post" / "A new post". Title Case on the top buttons and sidebar, sentence case on action buttons. | low | page `.js` files, `public/js/content/content_core.js` nav labels, `translations` |

Severity count: blocker 0, high 1, medium 9, low 18 (28 in all).

## Aura theme and button behaviour notes (added after the owner's addendum)

- Light theme and dark theme were both looked at on the Calendar (light looks right) and by a scan of all six pages in dark (light blocks found: Hub badges, Performance notes, Library picture boxes, Composer preview). The theme was switched only on the page (not saved) and put back to dark. Accent colours were not tried (the picker saves a user setting).
- The Content pages have no collapse or panel-hide button. Their toggles (channel chips, Month/Week/List, tabs, the "What readers see after See more" fold) all behave as expected, except the keyboard focus points in SC-023 and SC-024. The only Hub menu is the stock Frappe Actions menu.
- The Aura guide read: `skills/conversations-ui.md` (colours from `--aura-*` tokens, dark as `[data-theme="dark"]` overrides). `skills/content/` holds AI skills, not theme guides. No `reckon_aura_theme` guide file exists in this repo.

## What was checked and found fine

- Hub tiles open the right pages; Back and Forward work; refresh keeps the page.
- Calendar: month, week, list, channel filter, previous, next, Today, week start (Sat, Sun, Mon), + buttons, Enter dialog on a post (earlier or later, choose a time, Move it works, text that is not a date gives "Choose a day and a time.").
- Composer: empty Save gives a plain message; spaces-only is refused; double click Save gave one post; script text is removed from the body and `<b>` text in the title is shown as typed; emoji and Bangla keep; counter works; invalid dates give "Choose a valid date and time."; Make a copy works; Cancel this post works; Escape on the confirm keeps the post.
- Library: search with `<b>`, spaces, emoji, Bangla and 500 letters works; Enter in search works; delete removes the entry.
- Ideas: tabs New, Saved, Used, Not now; Move back to new ideas; Make a post fills the composer; Not now.
- Performance: period and channel filters work; import dialog shows "Choose a file first."; Escape closes it.
- Social accounts: required-field list is plain; the access token is hidden.
- No horizontal scroll at 390 or 768 px on the six Content pages. No console errors or failed (4xx or 5xx) calls seen.

## Not tested, and why

- "Give me this week's plan", "Write it for me", "Check tone and facts", "Give me new ideas", hashtag and repurpose: they call the AI provider (the AI is paused on erpdev with an invalid key). Rule: no real provider call.
- "Check Connection", "Publish Now", "Submit for Approval", Connect buttons in Integrations: real provider or send actions.
- Real mouse drag in the Calendar: the browser tool cannot drive HTML drag. The keyboard path and the move dialog were tested.
- Two tabs showing a live update: the Content pages have no live update; not testable.
- Non-manager refusal: no non-manager test user is available.
- Pagination of long lists: lists hold too few rows (3 to 4).
- Bangla: out of scope in this round. The language stayed English.
- Aura accent colours: the picker changes a saved user setting, so it was not used.
- Window widths 1280 px and 1914 px were not measured separately (main window about 1920 px, looks fine).

## Clean-up

- Library entries and any `QA2-` captions: deleted.
- Posts: `QA2-<b>x</b>…` (gfo8ur3hd2), `Copy of QA2-…` (gqno6f8g5u), `QA2-date check` (hcs3jbg7gc) are **Cancelled**; Content Items cannot be hard-deleted (the activity log links them). Please delete them by hand or on the database if needed.
- Ideas: `QA2-…` ini1hmt6vb and inij10h4ts are **Dismissed**; same reason.
- No account connected, no setting changed, no real post sent. Language is `en`. The Chrome tab was closed.

## Round 2: what was fixed (commit `35157bf`, assets `?v=20261217e`)

Fixed in the Content pages: SC-001 (title set on every visit), SC-002 (day read from the address too), SC-003 (the Hub tile shows the failed posts on the Hub),
SC-004 (name escaped in the delete confirm), SC-005 and SC-006 (one save at a time), SC-007 (long names wrap), SC-008 (message under the box),
SC-009 (warning for a time in the past), SC-010 (preview follows the theme), SC-011 (greyed button says why), SC-012 (Keep it / Not yet),
SC-013 (one Hub request), SC-016 (form banner in plain words and a plain headline when the account cannot be reached), SC-018 (Hub says
"Connected. You post this one by hand"), SC-019 (pictures get "Picture from <date>"), SC-020 (settings cards say On or Off),
SC-021 (a Saved mark after every save), SC-023 and SC-024 (focus ring and focus kept on the chip), SC-025 and SC-027 (Aura tokens, accent, text scale),
SC-026 (no inline styles), SC-028 (one name per page).

Not fixed here: SC-014, SC-015, SC-017 (shared DocType JSON and the Aura theme app, sent to the lead as exact edits) and SC-022 (needs the browser Network tab).

## Round 3 status (re-test on erpdev after `9b91493`, rounds 2 commits `35157bf` and `9ea4dea`)

Re-tested as Administrator, language `en`, dark theme (light checked on all six pages), after a hard refresh. Widths 390 and 768 px: no sideways scroll on any of the six pages. Records made: `QA2-` (post, caption, long caption, idea); all cleaned (see the end).

| ID | Status | What I saw |
|---|---|---|
| SC-001 | Fixed | Tab title was right on every in-app move (Hub, Calendar, Composer, Library, Ideas, Performance). One note: on a first visit the title took longer than 2.5 s to change (Ideas still showed "Content Library" at 2.5 s, correct at 5 s). |
| SC-002 | Fixed | With the composer already loaded, "+" on 22 Dec opens it with "2026-12-22 09:00". See SC-029 for past days. |
| SC-003 | Fixed | The "Did not go out" tile now shows the two failed posts on the Hub itself. |
| SC-004 | Fixed | Confirm box shows `QA2-<b>cap</b> 😀 বাংলা` exactly as typed, with No / Yes. See SC-030. |
| SC-005 | Fixed | Double click on Save in "Save this caption": one library entry. |
| SC-006 | Fixed | Double click on Save idea: one idea. |
| SC-007 | Fixed | A 300-letter name wraps inside the card, no cut-off. |
| SC-008 | Fixed (Library box and Ideas box) | A name of only spaces shows "Give it a name." / "Give your idea a few words." under the box. The Composer empty topic was not re-tested. |
| SC-009 | Fixed | 2020-01-01 shows "That time has already passed. Choose a time later than now." under the field. |
| SC-010 | Fixed | Preview card follows the dark theme, text readable. |
| SC-011 | Fixed | Disabled buttons now carry a hint ("Choose a channel.", "Facebook has no words yet.", "Save your changes first."). |
| SC-012 | Fixed | Box has "Keep it" and "Cancel this post". Escape keeps the post (still Draft). |
| SC-013 | Fixed | One `hub_summary` request on a Hub load. |
| SC-014 | Open, as decided | Titles still read "Sales Social Account / Post". |
| SC-015 | Partly fixed | The Image field text is now plain (no "public file" hint). The field is still an "Attach Image" field, which stores the file in Frappe File, not Drive. Open for the lead (shared DocType JSON). |
| SC-016 | Fixed, one leftover | Banner and red message are plain words now. "Last Error" still shows raw provider text: "Facebook Page: (#200) Provide valid app ID" (see SC-031). |
| SC-017 | Open | Access Token box is still a bright grey block in dark (Aura rule, outside this repo, as noted). |
| SC-018 | Still open (low) | Hub says "Connected. You post this one by hand" while the Integrations card says "Instagram: Professional accounts: posts, messages and comments" and is Connected. The status now agrees, the "by hand" wording still does not match the card text. |
| SC-019 | Fixed | Pictures read "Picture from Dec 17", "Video from Dec 10". |
| SC-020 | Fixed | Social publishing card now shows "Off", not "Not connected". |
| SC-021 | Fixed | "Saved." appeared after a date-only change. |
| SC-022 | Still open (now with URLs) | Requests over 3 s on the Library page, all from Drive file proxies: `/api/method/reckon_sales_agent.api_v1_media.asset_file` 8806 ms, 7645 ms, 6405 ms, 5290 ms and `/api/method/reckon_sales_agent.api_v1_video.video_file` 4032 ms. Hub, Calendar, Composer, Ideas, Performance: nothing over 3 s. Likely file: the `asset_file` and `video_file` handlers (thumbnails are fetched from Drive one by one on every visit). |
| SC-023 | Fixed | Visible focus ring on the focused channel chip. |
| SC-024 | Fixed | Space toggles the chip and keyboard focus stays on it. |
| SC-025 | Fixed | Dark scan of all six pages: no solid pale blocks. Light theme looks right too (Performance note, badges). |
| SC-026 | Fixed | No inline styles left in the Content page scripts except one data-driven width on the Performance meter (`content_views.js:106`, `style="width:${pct}%"`). That one is needed for the value; it could be set by script if the lead wants zero. No hard-coded hex in page scripts; `content.css` has hex only as last fallback inside `var(--aura-…, …)` on lines 5 to 13. |
| SC-027 | Fixed | Setting `--aura-accent` to red turned the "+" buttons and today's border red. |
| SC-028 | Fixed | Sidebar, page heading, top buttons and tab title use the same six names. (Only "Post Composer" and "Performance" lack the word "Content", which looks intended.) |

**Counts:** 28 re-tested: 23 fixed, 1 partly fixed (SC-015), 4 still open (SC-014 by decision, SC-017 outside this repo, SC-018, SC-022). Reopened: 0. New: 3 (all low).

### New bugs found in round 3

| ID | Page | Steps | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| SC-029 | Calendar to Post Composer | Press "+" on a day that is already past (for example 5 Dec, today is 17 Dec). | Either the "+" is not offered for past days or the composer says why the day is not used. | Composer opens with "Go out on" empty, and no message says the day was ignored. | low | `content_studio.js:98` (past day is silently dropped) and `content_calendar.js` |
| SC-030 | Content Library, Delete confirm | Save a caption whose name is 300 letters with no spaces, press Delete. | The name wraps or is cut inside the box. | The name runs past the right edge of the confirm box. | low | `content_library.js` confirm text (needs `overflow-wrap:anywhere` on the confirm box or a shortened name) |
| SC-031 | Social account form | Open an account whose last check failed (Facebook "Reckon CoPilot"). | Plain words in "Last Error". | Shows the raw provider text "(#200) Provide valid app ID". | low | shared DocType JSON / `social_accounts.py` (where Last Error is written) |

## Not tested in round 3

- AI actions (plan, write, check tone, new ideas, hashtags): real provider calls, AI is paused.
- Check Connection, Publish Now, Submit for Approval, Connect buttons: real provider or send actions. No account was connected.
- Real mouse drag in the Calendar and non-manager refusal: the tool cannot drag; no non-manager user.
- Composer empty topic message and the Performance upload dialog were not repeated.
- The accent was tested by overriding `--aura-accent` on the page for a moment; the saved user setting was not changed.

## Round 3 clean-up

- Library: both `QA2-` captions deleted. Ideas: `QA2 idea` set to "Not now". Post `gobiu078o9` ("QA2-r3 topic") is Cancelled (posts cannot be hard-deleted).
- Round 1 records are still Cancelled or Dismissed (ids above). Language `en`, theme restored to dark (page only), no setting changed, localStorage not cleared, no account connected, nothing sent.

## Round 4 status (re-test on erpdev, `f75fab1`, assets `?v=20261217f`)

Administrator, language `en` at the start and at every action (see the note on a Bangla blip below), dark theme, hard refresh first.

| ID | Status | What I saw |
|---|---|---|
| SC-029 | Fixed | "+" on 5 Dec (past) opens the composer with a notice "That day has already passed, so no time was set. Choose a day from today on." "Go out on" stays empty. One leftover: the address keeps `?planned_date=2026-12-05`. |
| SC-030 | Fixed | The 300-letter name wraps inside the Library delete confirm; No / Yes stay visible. |
| SC-031 | Fixed | A plain note sits under "Last Error": "This is the platform's own message, so it can sound technical. Press Check Connection, or connect the account again." The raw text is still shown, as designed. |
| SC-018 | Fixed | Hub row reads "Connected. Posts from here are made by hand". Other channels read "You post this one by hand". |
| SC-014, SC-015, SC-017, SC-022 | Unchanged (decided or outside this repo) | SC-022: see the request list below. |

All earlier fixes (SC-001 to SC-028) still hold in a quick pass: tab title right on all six pages at 3.6 s, no pale solid blocks in dark, light theme readable on the Hub, one `hub_summary` request, one data-driven inline width left (`content_views.js:106`).

**Full pass:** six Content pages, the Social account form and the Integrations cards: no console errors; no sideways scroll at 390 px or 768 px (all six pages and Integrations); Social publishing card says "Off"; Facebook "Needs attention / Reconnect needed", Instagram "Connected", LinkedIn, X, TikTok, YouTube "Not connected". Labels and names are one style.

**Calendar drag with the real mouse (`left_click_drag`):** works. A post dragged from 24 Dec to 26 Dec showed "Moved." and the day changed (stored `planned_at` 2026-12-26 03:00:00, which is 09:00 local, so the time of day is kept).

**Non-manager refusal:** not tested. Non-manager users exist, but I cannot sign in as them (shared session, no passwords) and I was told not to create users or change roles.

**Requests over 3 s, for the record (Library page, fresh load):** `/api/method/reckon_sales_agent.api_v1_media.asset_file` 8545 ms, 5943 ms, 4614 ms, 3450 ms; `/api/method/reckon_sales_agent.api_v1_video.video_file` 7331 ms; `/api/method/reckon_sales_agent.api_conversations.dock_access` 3138 ms (the Conversations dock, not Content). Hub: none over 3 s. Media files left untouched.

### New in round 4

| ID | Page | Steps | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| SC-032 | Content Calendar, drag | Drag a post (24 Dec) onto a day that has passed (16 Dec), then watch for a message. | A short notice such as "That day has already passed." | The post stays where it was and no message appeared (looked about 1.5 s after the drop). Could not tell if the drop is refused by design. | low | `content_cal.js` drop handler |

### Note for the lead: language blip

While my 390 px and 768 px runs were going (frames loaded one after another over about 90 s), the page titles came back in Bangla for a while ("কনটেন্ট হাব" and so on), and the last frame was English again. Before and after the run, `frappe.boot.lang` and the Administrator user language were `en`. Someone else's Bangla check appears to have set `bn` for a short time and put it back. I did not change the language. The widths were measured while it was Bangla, so they hold for both languages (no sideways scroll).

### SC-032 re-test (round 4b, `a0bd70b`, fix `3bd5fad`, assets `?v=20261217g`)

Administrator, language `en`, hard refresh first. Post `7qslf15dj5` ("QA2-r5 topic", Facebook, Draft, planned 22 Dec 09:00).

| ID | Check | Result |
|---|---|---|
| SC-032 | Real mouse drag of the post onto a past day (16 Dec). | **Fixed.** The post stays on 22 Dec, an orange toast shows "That time has already passed. Choose a time later than now.", and the same message stays in a bar at the top of the page (with a Close button). |
| SC-032 | Real mouse drag onto a future day (24 Dec). | "Moved." shows and the post is on 24 Dec; `planned_at` 2026-12-24 03:00:00 (09:00 local kept). Still works. |

Note: the Composer saved this post with no planned time (the "Go out on" box stayed greyed), so I set `planned_at` on my own QA2 post by hand to put it on the calendar. Not a new finding unless that box is meant to be usable.

Clean-up: `7qslf15dj5` is Cancelled. Language `en`, nothing sent, no setting changed, `localStorage` not cleared, tab closed.

## Round 4 counts

Re-tested 4 (SC-029, SC-030, SC-031, SC-018): 4 fixed. 28 earlier items still hold. 1 new low bug (SC-032), now fixed (see re-test above). Open overall: SC-014 (decided), SC-015 (Drive rule, lead), SC-017 (Aura, outside this repo), SC-022 (decided, not adopted).

## Round 4 clean-up

- Post `ueao85m0jg` ("QA2-r4 topic") is Cancelled (posts cannot be hard-deleted). The long `QA2yyy…` caption is deleted from the Library. No idea created in this round.
- Language `en`, theme restored to dark (page only), no setting changed, `localStorage` not cleared, no account connected, nothing sent.
