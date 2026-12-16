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
| 10 | Quick replies: delete | PASS (second pass, after deploy 798bc17) | Added then deleted through the screen; list shows 0. |
| 11 | Macros: add with a step | PASS (second pass) | "Add a label" step saved; edit shows the saved step; saving the edit made no duplicate; delete works. Minor: list says "1 steps". |
| 12 | Automatic rules: add | PASS (second pass) | Rule added switched off with an "Add a label" step, saved (1 action), deleted through the screen. |
| 13 | Working hours (SLA calendar) | PASS (second pass) with B-14 | Saved with Monday 09:00-17:00, a day off and Asia/Dhaka; API returned the weekday by name and the holiday list. Edit showed the opening time blank (B-14, fixed in a39bccb, not deployed yet). The time zone field shows a grey "Asia/Dhaka" hint but is empty, so saving fails until it is typed (sent to CA2). Delete works. |
| 14 | Answer time (SLA policy) | PASS | Added "QA test SLA" (30 / 240 min), saved, listed. Deleted by the API (UI delete broken, B-4). |
| 15 | Customer rating (CSAT) settings page | PASS after fix B-15 | The page said "Does not ask" for every inbox and a saved setting was not shown, because the inbox list left out `csat_enabled` (fixed in 04c3631). Switch on, message saved and read back through the API; switched off again afterwards. |
| 16 | Labels, Teams, People, Details about people, My alerts, Data and privacy: pages load | PASS | Every section of Conversation settings opened without console errors. |
| 17 | Reports: CSAT trend, Busiest hours, totals, by person/team/label/channel, AI assistant block | PASS | Trend shows the empty sentence "No customer ratings yet in this time."; busiest-hours chart has a text alternative ("The busiest hour is 12:00"); download button present. |
| 18 | Settings page and Chat and channels page | PASS | Inbox card with Settings / Held messages / Send a test. "Send a test" says "It works. The chat is ready." The inbox settings dialog shows allowed sites, look, language, Turnstile mode. |
| 19 | Help Center admin | PASS page, **FAIL plain-language** B-7 | Page loads (portal, topics, filters, empty state). **New article** opens Frappe's standard Help Article list, then the standard form (Portal, Category, Locale, Slug, Body markdown). Not a plain-language editor. No article was saved. |
| 20 | Bangla (Administrator set to `bn`, then back to `en`) | PASS | Inbox, Reports and Settings and Chat and channels are fully Bangla. One English leftover: the unassigned row in Reports reads `(NONE)` (B-9). Language restored to `en` (confirmed by the server reply). |
| 21 | Phone width (390 px) and tablet (768 px) | PASS with defect B-10 | The real Chrome window would not resize (reported innerWidth stayed 1914), so the inbox was loaded in a 390 px and a 768 px same-site frame. One pane at a time (list, then thread), bottom bar present, **no horizontal scroll** (scrollWidth equals width). At 390 px the thread header squeezes the title into a one-letter-wide column. |
| 22 | Customer rating after resolve | PARTIAL, B-16 | Resolving sent the survey message to the visitor, but the website chat showed the literal text `{{rate_link}}` instead of a link (fixed in 7d91801, needs a bench restart). Rating click-through and CSAT trend with data not re-run until that is deployed. |
| 23 | Widget staff reply reaches the visitor | PASS (second pass) | Visitor message appeared in the inbox; the staff reply showed in the widget. Attachment and mail transcript are owner-side (Drive, mail). |
| 24 | Widget panel on a desktop page | PASS (second pass) | Closed 76x76; open 400x640 bottom-right, not full screen (needed a fresh load of `rsa_widget_frame.js`: the first open used a cached older copy). Phone width not re-run (real window cannot be resized). |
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

Second pass (after deploy 798bc17), new defects:

| ID | Defect | Fix |
| --- | --- | --- |
| B-14 | Editing saved working hours showed a blank opening time (server sends `9:00:00`, a time field needs `09:00`). | a39bccb, not deployed |
| B-15 | Customer rating screen always said "Does not ask"; saving it untouched would have switched rating off. | 04c3631 (server file, restart) |
| B-16 | Website chat showed `{{rate_link}}` instead of the rating link. | 7d91801 (server file, restart) |
| Note | Escape closes the inbox settings dialog (B-12): PASS after deploy. Inbox loaded without the blank-page error on every load this pass (B-1 no longer seen). Time zone hint-only field and "1 steps" wording left to CA2. | |

## Third pass (scope extension: every row that needs no key)

Same erpdev site, Administrator, Claude in Chrome. Deploy state at the start: 798bc17 live, but not a39bccb, 04c3631,
7d91801 or c090d6d (`merge_contacts` still missing on the server).

| # | Row | Result | Evidence |
| --- | --- | --- | --- |
| 28 | Help Center: New article editor | PASS (B-7 closed) | Plain editor: Title, Language, Topic, Text with live preview, Save draft, Publish, Send for review, Archive, History, Write a translation, Import. Draft saved, published after a confirm dialog, archived. |
| 29 | Help Center: public portal | PASS | Not public: `/help/qa-help` and the article return 404 to a visitor with no cookies. After "Open to the public": home 200 and lists the article, article page 200 with its text, JSON-LD and CSP header present. Made private again: 404. |
| 30 | Help Center: public search | PASS with note | Hit for "delivery", "No answer" page for a made-up word, script text in the query is not echoed back as a result. Note B-17. |
| 31 | Assign | PASS | Select offers Not assigned, Administrator, one teammate; choosing Administrator wrote "Assigned to System Admin" in the thread. |
| 32 | Visitor message reopens a resolved conversation | PASS | Resolved conversation #4 came back as Open with an unread badge. |
| 33 | Widget at phone width (frame 386 px) | PASS | Chat takes the whole frame (386x776), message sent, appears in the inbox. Desktop panel 400x640 (row 24). |
| 34 | Data and privacy: export of a throwaway visitor | PASS | `export_contact` returns conversations, notes, surveys, sessions and a note on what is left out; no token or secret in it. Checked in the page, no file was downloaded. |
| 35 | Data and privacy: delete a throwaway visitor | PASS | After Delete this person's data the inbox shows "No messages yet" and the visitor's own chat (same browser) is empty. |
| 36 | Merge on a throwaway contact | PASS (after deploy 3815a73) | Two throwaway visitors; Merge dialog found the other by its short name, merged A into B; both conversations then show contact B. Erasing B afterwards removed both conversations' messages (2 conversations, 4 messages, 1 survey). |
| 37 | Rating flow end to end | PASS (after deploy 3815a73) | Customer rating screen shows the saved state ("Asks for a rating"). Resolving sent the survey with a real one-use link in the website chat; the page opened, score 4 plus comment saved ("Thank you. We got your rating."), the address lost its token. Using the same link again: "This link is no longer valid." and no second rating. Reports CSAT: count 1, average 4. After erase: 0. Minor: the page shows the empty form again when an used link is opened. |
| 38 | Bangla (Administrator to `bn`, back to `en`) | PASS | Help Center, article editor, rules, hours, channels, Customer rating, macros, inbox, reports all Bangla; `(NONE)` is fixed. One English paragraph on the Support assistant page ("The assistant knows nothing yet. Add a source and it will start...", B-18). Language restored to `en` and read back. |
| 39 | Keyboard only | PASS | 30 Tab presses on the inbox: every stop is a named button or input, order follows the screen (header, menu, search, folders, labels, channels, list tabs, conversations), every stop shows a focus ring, no trap. |
| 40 | 390 px: Help Center, article editor, hours, reports, channels | PASS | No sideways page scroll on any; article editor stacks with the preview below. |
| 41 | Automatic rules, reports | PASS | Rules: second pass (rows 12). Reports: first pass rows 17, still loading in Bangla and English. |

New observations: **B-17** (CA4) the public search page returned an archived article for a query that had been run just before archiving, while new queries did not find it: public pages are cached (5 to 15 minutes), so archived or private content can stay visible that long. **B-18** (CA4 or CA6) one English paragraph on the Support assistant page in Bangla. The Help Center has no way to delete an article (Archive only); the test article stays archived in "QA Help Center" (private).

Fourth step (after deploy 3815a73, which carries a39bccb, 04c3631, 7d91801, c090d6d): rows 36 and 37 pass; working-hours
edit (B-14) shows 09:00 and 17:00 after a fresh load. **B-19:** the browser kept the old `conv_settings.js` and
`rsa_widget_frame.js` because the `?v=` in the page scripts was not bumped (the edit screen still showed the old blank
time until the file was reloaded with a cache refresh). Bump the `?v=` on every deploy that changes a front-end file.

CA2 pushed 965aaef after this pass: a guard for B-19 (`tests/test_conv_asset_versions.py`, `scripts/conv_asset_versions.py`,
all conv loaders now `?v=20261216d`), the used-rating-link page checked on load, and the working-hours time zone
prefilled. Front-end only; **not yet deployed, so not re-tested live** (re-test: open a used rating link, add working hours
without typing a time zone).

Fifth step (after deploy bfa1e0f, migrated): all re-run rows pass.

| Row | Result | Evidence |
| --- | --- | --- |
| B-19 fresh load | PASS | Page loaded `conv_*.js?v=20261217b` on first load, no manual cache refresh. |
| Working hours without typing a time zone (965aaef) | PASS | Time zone field starts as Asia/Dhaka; saved with only a name and Monday 09:00-17:00, API shows `Asia/Dhaka`. Deleted. |
| Used rating link on load | PASS | The link from the earlier pass opens "This link is no longer valid." at once, no form. |
| Help Center: delete a never-published draft | PASS | Delete is shown only for the draft (not for the archived or published article); confirm text says it was never published and cannot be undone; the article is gone from the list. |
| Help Center: archived content cached (B-17) | PASS, improved | Public pages now send `max-age=60`, the article page `no-cache`. After archiving, the article page and the home list dropped it at once; the one cached search page cleared within about a minute (was 15). |
| Support assistant in Bangla (B-18) | PASS | No English text left on the page. Language restored to `en` and read back. |

Cleanup: portal private again (404 to a visitor), test draft deleted, hours deleted, language `en`; the earlier test article stays archived (published articles have no delete).

Cleanup before: portal made private again, article archived, throwaway visitors erased (two empty conversation shells remain as the deletion record), widget key removed from the browser, language `en`, no setting left changed.

## Sixth step: WhatsApp, inbound only (erpdev, after 26ecff2)

No safe sender exists: erpdev has one Active WhatsApp account and there is no fake outbound switch, so a reply, template or
auto-reply would reach Meta. By the lead's decision only inbound was run: `Incoming` WhatsApp Message records for a made-up
number (+8801999000123) on the Company's account; nothing was sent, the account and the auto-reply and approval settings
were not touched. Before starting: no Company had the assistant's Auto reply on, and no `Outgoing` WhatsApp Message was
created at any point (4 records inserted, all `Incoming`, 0 left afterwards).

| Row | Result | Evidence |
| --- | --- | --- |
| Inbound to a conversation | PASS | A new conversation appeared in the WhatsApp channel (#12, unread, "QA WhatsApp Tester", phone shown); a second message joined the same thread. |
| Same message delivered twice | PASS | A duplicate with the same message id added no second copy; the thread shows 3 messages for 4 records. |
| Contact panel | PASS | Name, phone, New conversation, Merge, They asked us to stop, Download their data, Block, Delete, assignment, team, priority, labels. |
| Orders block | PARTLY | "Customer dashboard" shows "No customer record is linked to this conversation yet." (the empty state, correct for a new number). A linked customer with orders was not built, so the filled block is not seen here. |
| Bangla | PASS | The inbox, WhatsApp thread and contact panel are Bangla; only the customer's own text, the channel name and the brand names are English. A Bangla message shows correctly. Language restored to `en`. |
| Delete this person's data | PASS, one note | Messages are gone, conversation shows as the deletion record. The contact's Sales Prospect row (the lead, with the phone number) and the empty conversation shell stay because the audit rows link to them. See the note below. |

Not run: no safe sender; covered by unit tests only.

| Row | Not run because | Unit tests that cover it |
| --- | --- | --- |
| Delivery ticks from real receipts | needs a real send | `test_conv_wa2.py`: forward-only states, repeats change nothing, out-of-order, failure reasons, another Company cannot touch it, hook never raises |
| Message sent outside the inbox | needs an `Outgoing` record, which sends | `test_conv_wa2.py`: recorded once as an agent message and not sent, own and campaign sends not copied, failed outside message not recorded |
| Template picker with a closed window | needs a real template send | `test_conv_wa2.py`: list shows numbers, templates only and the window; text refused when the window is closed and a template goes; blocked contact gets no template; other Company's account never used. `test_conv_channels.py`: window rule, send text and template |
| Auto-reply switch off stays silent | any "on" state could send | `test_conv_whatsapp_auto.py`: everything off by default; no reply and no draft until the owner switches on; only the owner can switch on; Company switch off keeps it a draft |
| First reply to a new contact waits for approval | approving sends | `test_conv_whatsapp_auto.py`: first reply waits for approval; trusting new contacts lets it go; every reply writes an audit entry with ids only; test mode never sends |

Note for the lead (not a failure): after "Delete this person's data" the Sales Prospect keeps the phone number and the
empty conversation shell stays (both linked from the kept audit rows). If erase should also clear the number on the lead,
that is a CA1 decision. Two test leftovers remain on erpdev for that reason: conversation #12 shell and prospect
PROS-001571 (made-up number +8801999000123, Reckon Technologies Ltd.); they cannot be deleted while the audit rows link to them.

Cleanup: 4 WhatsApp Message records deleted, language `en` (read back), no setting changed.

## Seventh step: WhatsApp Connect card (erpdev, after 7d92401)

Looked at only. "Connect WhatsApp" was never pressed (there is no fake Meta on erpdev) and nothing was sent.

| Row | Result | Evidence |
| --- | --- | --- |
| Conversations settings > WhatsApp card | PASS | Intro line, state sentence, "Meta charges you directly: add your own payment method in WhatsApp Manager (we cannot pay for it).", and the Connect WhatsApp button. |
| State "Not connected" | PASS | The Company has no connection of its own: "Not connected. Connect your own WhatsApp number to chat with customers here." The API answer holds only state, tone, text, the two can-flags, number, name, date and problem. No token or PIN. |
| Setup answer | PASS | Keys are app_id, config_id, version, extras (no secret). |
| Bangla | PASS | The whole card is Bangla, including the "Meta charges you directly" line and the button. Only brand names (WhatsApp, Meta, WhatsApp Manager) stay in Latin letters. English restored and read back. |
| Inbox shows the WhatsApp channel | PASS | The channel list in Conversations shows WhatsApp (seen in the previous pass). |
| Connected, Expired, Disconnected, Waiting for Meta approval, Reconnect banner in the thread | Not run: no safe way | Each needs a connection row or the platform "Meta app status" switch; making one would change real WhatsApp routing for Reckon Technologies Ltd. Covered by unit tests: `test_whatsapp_signup.py` (states, messages), `test_conv_es3.py` (Reconnect path), `test_es_security.py` (no fallback for a connection that is not live). |

Owner note: erpdev has the Meta App ID but no "WhatsApp Embedded Signup configuration ID", so Connect could not start a real signup there anyway (owner checklist step 5).

Cleanup: language `en`; no record created or changed.

## Cleanup done

Quick reply "QA test reply" deleted; SLA "QA test SLA" deleted; test visitor, conversation, note, label link removed
with **Delete this person's data**; macro never saved; Administrator language back to `en`; no Help Center article saved.
The widget script added to the page lives only in that browser tab. Skipping the welcome tour set the usual
`rsa_tour_done` flag in the browser.

Second pass cleanup: quick reply, macro, rule and working hours deleted through the screens; rating setting switched
back off; test visitor removed with **Delete this person's data**. One empty conversation shell (#1, "No messages
yet") stays: the product keeps a short deletion record by design.

## What is left for the owner or the lead

1. Deploy `main` (a39bccb, 04c3631, 7d91801: restart needed for the two server files, no migrate), then re-run the rating
   click-through (row 22), working-hours edit (B-14) and the Help Center editor.
2. Rows 26-27 as in the checklist (production config check, channels with real keys).
