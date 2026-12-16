# Conversation Agent: integration test results (erpdev, 2026-12-16)

Run by CA5 in Claude in Chrome on `erpdev.reckon.tech` as Administrator (already signed in; no password or key typed or
printed). Deployed build under test: the one at `?v=20261216b` (96c0e18). Scope: everything that needs no owner key and no
real external account. **Not covered here (the lead runs them):** Support assistant eval, suggest-reply, summaries,
retrieval modes. **No deploy, migrate or production change was made.**

Legend: **PASS**, **FAIL** (a defect; fix commit named, not yet deployed), **BLOCKED** (needs the owner or a deploy),
**NOT RUN**.

## Result table

| # | Area | Result | Evidence |
|---|---|---|---|
| 1 | Inbox opens, list, tabs, rail, counts | PASS (1 flake, see B-1) | Sales Inbox renders list, rail (menu, labels, channels), Mine / Not assigned / All counts. On one full page load the inbox stayed **blank** with console `TypeError: e is not a function` at `new ConvApp`; the next reload worked. |
| 2 | Widget loads on a test page and sends | PASS with defect B-2 | Allowed origin is the site itself, so the loader from the Embed snippet was added to an erpdev page. Bubble appeared, opened, sent "QA integration test message". It reached the inbox as a new Website conversation (Not assigned). |
| 3 | Staff reply, private note | PASS | Reply sent (ticks shown); private note shown with the yellow "only your team sees this" style. Minor: the note author reads "System" while the reply reads "Administrator" (B-8). |
| 4 | Labels (add on a conversation) | PASS with defect B-3 | Label added, timeline line "Label added: needs-human". The details panel showed the chip as `[object Object]`. |
| 5 | Priority | PASS | "Priority changed to High" in the timeline. |
| 6 | Assign | NOT RUN | The select re-rendered after the label change; not repeated. |
| 7 | Resolve, reopen | PASS (resolve) | "Status changed to Resolved"; list count updated. |
| 8 | Delete person's data | PASS | Plain dialog ("messages, notes and chat history will be removed for good. We keep a short record"); conversation gone, "Deleted". The test record is removed. |
| 9 | Quick replies (canned): add | PASS | Saved, shown as `/qatest`. |
| 10 | Quick replies: delete | **FAIL** B-4 | Server error: `delete_canned_response() missing 1 required positional argument: 'id'`. Test record removed with the correct call afterwards. |
| 11 | Macros: add with a step | **FAIL** B-5 | "Fill in 'label' for this action." with a label chosen. Not saved. |
| 12 | Automatic rules: add | BLOCKED by B-5 | Same step editor and same defect, by code. |
| 13 | Working hours (SLA calendar) | **FAIL by code** B-6 | Not run live. Code sends weekday as a number and `holidays_json`; server reads the weekday name and `holidays`. |
| 14 | Answer time (SLA policy) | PASS | Added "QA test SLA" (30 / 240 min), saved, listed. Deleted by the API (UI delete broken, B-4). |
| 15 | Customer rating (CSAT) settings page | PASS (page loads) | Lists the inbox. The survey and rating flow were **not run** (see 22). |
| 16 | Labels, Teams, People, Details about people, My alerts, Data and privacy: pages load | PASS | Every section of Conversation settings opened without console errors. |
| 17 | Reports: CSAT trend, Busiest hours, totals, by person/team/label/channel, AI assistant block | PASS | Trend shows the empty sentence "No customer ratings yet in this time."; busiest-hours chart has a text alternative ("The busiest hour is 12:00"); download button present. |
| 18 | Settings page and Chat and channels page | PASS | Inbox card with Settings / Held messages / Send a test. "Send a test" says "It works. The chat is ready." The inbox settings dialog shows allowed sites, look, language, Turnstile mode. |
| 19 | Help Center admin | PASS page, **FAIL plain-language** B-7 | Page loads (portal, topics, filters, empty state). **New article** opens Frappe's standard Help Article list, then the standard form (Portal, Category, Locale, Slug, Body markdown). Not a plain-language editor. No article was saved. |
| 20 | Bangla (Administrator set to `bn`, then back to `en`) | PASS | Inbox, Reports and Settings and Chat and channels are fully Bangla. One English leftover: the unassigned row in Reports reads `(NONE)` (B-9). Language restored to `en` (confirmed by the server reply). |
| 21 | Phone width (390 px) and tablet (768 px) | PASS with defect B-10 | The real Chrome window would not resize (reported innerWidth stayed 1914), so the inbox was loaded in a 390 px and a 768 px same-site frame. One pane at a time (list, then thread), bottom bar present, **no horizontal scroll** (scrollWidth equals width). At 390 px the thread header squeezes the title into a one-letter-wide column. |
| 22 | Customer rating after resolve, CSAT trend with data | NOT RUN | Needs the survey switched on for the inbox and a rating from the visitor side. |
| 23 | Widget staff reply reaches the visitor; attachment; transcript by mail | NOT RUN | The widget page was replaced by the next navigation. Attachment and mail go to Drive and mail (owner-side). |
| 24 | Widget at phone width | NOT RUN | The deployed widget covers the whole page even on a desktop (B-2), so a phone check would add nothing until it is fixed. |
| 25 | Accessibility spot checks | PASS | Reports and Inbox: every button, link, input and select has a name; charts have `aria-label`; landmarks (Conversation menu, Customer details), `role="status"` live region; no target under 24 px. Open issues: B-11, B-12. |
| 26 | Read-only server checks | NOT RUN | No server access was used in this run. `prod_config_check.py` on production stays with the owner. |
| 27 | Channels needing keys (email, WhatsApp, Meta, Telegram, SMS, real Turnstile) | BLOCKED | Owner credentials, as in the checklist. |

## Defects found

All fixed in `main` unless noted. **None is live on erpdev yet: they are front-end files, so the next deploy plus a
`bench build` (or a bumped `?v=`) is needed. No migrate.**

| ID | Severity | Defect | Fix commit | Regression test |
|---|---|---|---|---|
| B-1 | High (intermittent) | Inbox sometimes blank: the page loaded its script files side by side and the app script ran before the helper script (`e is not a function`) | 621a939: the three pages load one file at a time | `ConversationPagesLoadTheirFilesInOrder` |
| B-2 | High | Website chat covers the whole page on a desktop. The frame decided "phone" from its own width (the 76 px bubble), so it always asked for full screen | a512c82: the frame uses the host page's phone flag | `WidgetOpensAsAPanelOnDesktop` |
| B-3 | Medium | Details panel shows `[object Object]` for a label | cffb615 | `LabelsInTheDetailsPanelAreNames` |
| B-4 | High | Delete in Conversation settings fails for every list (screen sends `name`, server wants `id`); edit also could not name the record | e9e6e22 | `SettingsScreenSendsTheNamesTheServerReads` |
| B-5 | High | A macro or rule step that has a setting (label, person, team, priority...) can never be saved (screen sends `params_json` text, server reads `params`) | 44dbe99 | `MacroAndRuleStepsSendParams` |
| B-6 | High (by code) | Working hours: weekday number and `holidays_json` versus name and `holidays` | 123ed20 | `WorkingHoursSendWhatTheServerReads` |
| B-13 | Medium | Add, Save and the empty-state Add button: dark text on purple (about 2:1) because `.cvs button { color: inherit }` beat the button rule | 44dbe99 | `PrimaryButtonsKeepWhiteText` |

Not fixed, sent to the owner:

| ID | Owner | Finding |
|---|---|---|
| B-7 | CA4 | Help Center "New article" goes to the raw Frappe form (Slug, Locale, Body markdown). The plain-language rule asks for a friendly editor. |
| B-8 | CA2 | Private note author shows "System" instead of the person. |
| B-9 | CA2 | `(NONE)` in Reports is not translated (the other rows are). |
| B-10 | CA2 | Phone width: thread header title wraps one letter per line next to the Resolve button and icons; shorten or stack the header at 400 px. |
| B-11 | CA2 | Macro, rule and hours step rows: the action select and value select have no label (the screen reader hears only the current value). |
| B-12 | CA2 | Pressing Escape does not close the inbox settings dialog (only the Close button does). |

## Cleanup done

Quick reply "QA test reply" deleted; SLA "QA test SLA" deleted; test visitor, conversation, note, label link removed
with **Delete this person's data**; macro never saved; Administrator language back to `en`; no Help Center article saved.
The widget script added to the page lives only in that browser tab. Skipping the welcome tour set the usual
`rsa_tour_done` flag in the browser.

## What is left for the owner or the lead

1. Deploy `main` to erpdev (front-end build, no migrate), then **re-run rows 6, 10-13, 15, 22-24** (settings delete,
   macros, rules, working hours, the rating flow, the widget panel and phone view).
2. Rows 26-27 as in the checklist (production config check, channels with real keys).
