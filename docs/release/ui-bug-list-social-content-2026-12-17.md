# UI bug list, Social Content area, round 1 (test and list only)

Date: 2026-12-17. Site: erpdev.reckon.tech (sandbox) as Administrator, English. Nothing fixed in this round.
Tester: Social Content QA side session. Test records were named `QA2-` (see "Clean-up" at the end).

## Coverage

Navigation = sidebar, direct URL, link from another page, Back, refresh, title, sidebar item.
The 1914 / 1280 px columns were only looked at in the main window (about 1920 px). 768 and 390 px were measured in same-site frames.

| Page | Date | Navigation | Controls | Forms | Events | Responsive | Console |
|---|---|---|---|---|---|---|---|
| Content Hub | 2026-12-17 | FAIL (SC-001, SC-003) | PASS | n/a | PASS | PASS (390, 768) | PASS |
| Content Calendar | 2026-12-17 | FAIL (SC-001, SC-002) | PASS | PASS (move dialog) | PASS (Enter dialog, move) | PASS (390, 768) | PASS |
| Post Composer | 2026-12-17 | FAIL (SC-001) | PASS | FAIL (SC-008, SC-009, SC-011) | PASS (double Save gave one post) | PASS (390, 768) | PASS |
| Content Library | 2026-12-17 | FAIL (SC-001) | PASS | FAIL (SC-004, SC-005, SC-008) | PASS | PASS (390) | PASS |
| Content Ideas | 2026-12-17 | FAIL (SC-001) | PASS | FAIL (SC-006, SC-008) | PASS | PASS (390) | PASS |
| Performance | 2026-12-17 | FAIL (SC-001) | PASS | PASS (import dialog) | PASS | PASS (390) | PASS |
| Social accounts list + form + new form | 2026-12-17 | PASS | PASS | PASS (required-field list) | not tested | PASS (list scrolls inside its box) | PASS |
| Social posts list + form | 2026-12-17 | PASS | PASS (look only) | not tested | not tested | not tested | PASS |
| Integrations, social items (9 cards) | 2026-12-17 | PASS | PASS (look only) | not tested (secrets) | not tested | PASS (390) | PASS |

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
| SC-010 | Post Composer, "How it will look" | Type a post and look at the preview card. | Readable text. | Card is white with very pale text ("Your words appear here as you type", the title line). Low contrast, hard to read in the dark theme. | low | content studio preview CSS (`content_studio.js`) |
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

Severity count: blocker 0, high 1, medium 7, low 14 (22 in all).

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
- Window widths 1280 px and 1914 px were not measured separately (main window about 1920 px, looks fine).

## Clean-up

- Library entries and any `QA2-` captions: deleted.
- Posts: `QA2-<b>x</b>…` (gfo8ur3hd2), `Copy of QA2-…` (gqno6f8g5u), `QA2-date check` (hcs3jbg7gc) are **Cancelled**; Content Items cannot be hard-deleted (the activity log links them). Please delete them by hand or on the database if needed.
- Ideas: `QA2-…` ini1hmt6vb and inij10h4ts are **Dismissed**; same reason.
- No account connected, no setting changed, no real post sent. Language is `en`. The Chrome tab was closed.
