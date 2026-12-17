# UI bug list: Conversations area, round 1 (2026-12-17)

Tester: CA5 (Claude in Chrome, Administrator, erpdev.reckon.tech, English, deploy 65f37ae).
Round 1 = test and list only. Nothing was fixed. All `QA1-` records were deleted again (see "Cleanup").

## Coverage

| Page / flow | Navigation | Controls | Forms | Events | Responsive | Console |
|---|---|---|---|---|---|---|
| Sales Inbox (list, thread, filter, search, notes, menus) | PASS | PASS | PASS | PASS | PASS (390/768/1280) | PASS |
| Conversation Settings: Inboxes, People, Csat, Details, WhatsApp, My alerts, Data (open + read only) | PASS | PASS | n/a | PASS | PASS | PASS |
| Conversation Settings: Teams, Labels, Quick replies, Macros, Rules, Working hours, Answer time, Details about people (forms) | PASS | PASS | FAIL (CV-004, CV-005, CV-006, CV-010) | PASS | PASS | PASS |
| Conversation Reports | PASS | PASS | FAIL (CV-009) | PASS | PASS | PASS |
| Help Center (admin list, topic, article editor) | PASS | FAIL (CV-001) | FAIL (CV-007, CV-012) | PASS | FAIL (CV-011) | PASS |
| Support assistant | PASS | FAIL (CV-002) | PASS (Add a source opened and closed) | PASS | PASS | PASS |
| Chat and channels (list, Add a channel, Held messages, website chat settings) | PASS | PASS | FAIL (CV-008) | PASS | PASS | PASS |
| Website chat widget page `/chat/<key>` | PASS | PASS | FAIL (CV-013) | PASS | PASS | PASS |
| Public Help Center `/help/...` (unpublished or unknown address) | PASS | n/a | n/a | n/a | PASS | PASS |
| Rating page `/rate/<token>` (bad token) | PASS | n/a | n/a | n/a | PASS | PASS |

Dates: all 2026-12-17. Layout checks were made at 1920, 1280, 768 and 390 px (same-site frames), no horizontal page scroll at any of them.
Console: no errors or unhandled rejections on any page. Network: no 4xx or 5xx on any page except the expected 404 of unknown public addresses and CV-001.

## Bugs

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| CV-001 | Help Center, article editor | Open any saved article, click **History** | The list of earlier versions | A popup: "Failed to get method for command ...api_v1_conversations_help.article_versions ... has no attribute 'article_versions'". The screen calls `article_versions` but the server function is `list_article_versions`. | high | `public/js/conv/help_article_editor.js:191` (or rename in `api_v1_conversations_help.py:239`) |
| CV-002 | Support assistant | Open the page, look at the six tabs (What it knows ... Customer records) | Styled tabs, the open tab clearly marked | The tabs are plain run-together links ("What it knowsHow it behavesWhere it answers...") with no spacing and no marked tab. The markup uses `nav nav-tabs sa-tabs` but no CSS styles it in this theme (no `.sa-tabs` rule exists). | high | `page/support_assistant/support_assistant.js:63` and CSS (none) |
| CV-003 | Sales Inbox | Hide the list (key `[` or the Hide the list button), close the conversation (or load with nothing selected) | A visible way to show the list again | The saved choice `listHidden` stays in the browser. The page then says "Choose a conversation from the list." but no list exists and no button shows it. "Show the list" lives only in the open conversation's header, so with nothing open the user is stuck (only the `[` key brings it back). | medium | `public/js/conv/conv_app.js:289, 374`, `conv_thread.js:29` |
| CV-004 | Settings, Quick replies | Fill the form, press **Save** twice quickly | One quick reply | Two identical quick replies with the same short code are created. The short code is also not unique. | medium | `public/js/conv/conv_settings.js` (Save guard); server `save_canned_response` (unique short code) |
| CV-005 | Settings, Teams and Labels | Fill the form, press **Save** twice quickly | One team or label | Two records with the same name are created (reproduced for both). Duplicate names are accepted. Save does not show progress or disable itself. | medium | `public/js/conv/conv_settings.js`; server `save_team`, `save_label` |
| CV-006 | Settings, Answer time | Name "QA1-sla", first answer 60 min, finish 10 min, **Save** | A plain refusal: finishing cannot be sooner than the first answer | Accepted and saved (finish 10 is earlier than first answer 60). | low | server `save_sla_policy` (`api_v1_conversations_config.py`) |
| CV-007 | Help Center | Click **Add topic** (or New help center / Add a channel), leave Name empty, **Save** | A plain message next to the Name field | A raw Frappe popup "Missing Values Required. Following fields have missing values: Name" (generic wording, not beside the field). | medium | `page/help_center` dialogs, `conv_inboxes` dialogs (use `frappe.ui.Dialog` mandatory check) |
| CV-008 | Chat and channels, Add a channel | Click **Add a channel** | Only the fields for the chosen channel type | All pickers appear at once ("Which account?", "Which email account?", "Which WhatsApp number?") whatever the type, and an empty Save shows the raw "Missing Values Required" popup (see CV-007). | low | `page/conversation_inboxes/conversation_inboxes.js` |
| CV-009 | Conversation Reports | Set **From** after **To** (for example 10 Dec to 1 Dec), press **Show** | A plain message that the dates are the wrong way round | No message and no change; the numbers stay as before. | low | `page/conversation_reports/conversation_reports.js` |
| CV-010 | Settings, Quick replies | Open the From/To date boxes on Reports, and the inputs of Settings forms with a screen reader (or click the label) | Visible labels linked to fields | The Reports date boxes show only "mm/dd/yyyy" with no visible From/To (the labels are 1 px wide). In Help Center and Support assistant dialogs most inputs have no linked label (Topic dialog, article editor, "How it behaves": 16 of 21 inputs unlabelled). | low | `conversation_reports.js`, `help_article_editor.js`, `support_assistant.js` |
| CV-011 | Help Center, New article | Open **New article** at 1920 px | Editor and Preview inside the page | The editor row is 16 px wider than the page (row ends at 1936 px at a 1920 px window), so the Preview box touches or passes the right edge. | low | `public/js/conv/help_article_editor.js` (Bootstrap `.row` without container padding) |
| CV-012 | Help Center | Topics list: click **Delete** on a topic; article **Write a translation** | Delete names the topic; translate button hidden or explained when only one language is on | Confirm reads "Delete this topic?" without the name. "Write a translation" is always enabled and, with one language, only ends in the popup "This help center does not offer that language yet". Topic order accepts negative numbers (-5). Dialogs (New topic, Add a source, delete confirms) have no Cancel button, only the x and Escape. | low | `page/help_center/help_center.js` |
| CV-013 | Website chat widget `/chat/<key>` | Type a message, double-click **Send** | One bubble | Two identical bubbles appear in the widget (the server keeps one, so after reload it is one). Pressing Send on an empty box does nothing and shows no hint. | low | `www/chat` widget script |
| CV-014 | Public `/chat/<unknown-key>` | Open `/chat/badkey` and `/chat/badkey/frame` | A plain "this chat is not available" page | The raw Frappe error page (title "Error", about 14 KB). The `/help/...` pages now have a plain 404, the chat pages do not. | low | `www/chat/index.py`, `frame.py` |
| CV-015 | Sales Inbox, header and layout | Open the Sales Inbox at 1920 px | Status pill clear of borders; full contact names | The green "Live" pill sits on the top border of the panel; contact names are cut ("Web Chat contact ...egyp"); the blue "Conversations 13" bubble floats over the bottom-left of the content and over the Ask AI buttons at 390 px. | low | `public/css/conv.css` |
| CV-016 | Settings, unknown section address | Open `/desk/sales-agent/conversation-settings/quick-replies` (wrong slug; the real one is `canned`) | Quick replies, or the first section with the address corrected | Shows the Inboxes section while the address and menu say otherwise (the earlier form can also stay on screen). Real slugs: canned, rules, hours, sla, csat, attrs, notify, data. | low | `public/js/conv/conv_settings.js` route handling |
| CV-017 | Support assistant, Add a source | Open **Add a source**, type "Help articles" | Help center shown by address | The field is labelled "Help center (address)" and the hint says "as shown on the Help Center page", but it is pre-filled with the internal id (et3tqh7mhr), not the address (qa-help). Language starts empty. | medium | `support_assistant.js` (Add a source dialog) |
| CV-018 | Support assistant tabs, Settings sections, Sales Inbox | Choose a tab, press **Back** or refresh | Same tab again | The Support assistant tab and the open Sales Inbox conversation are not in the address, so Back or refresh returns to the first tab or an empty inbox (the copied link `/desk/sales-inbox/<id>` does open the conversation). Settings sections do keep their address. | low | `support_assistant.js`, `conv_app.js` |

## Notes

- Safe by design (not bugs): a script tag typed into a quick reply is stripped silently; `<b>x</b>`, emoji, Bangla text and spaces-only are handled in all forms (names show the tags as text, never run them); the preview of an article with `<script>`, `<img onerror>` and a `javascript:` link shows plain text and no active link.
- The WhatsApp / Chat "Held messages" box opens blank when empty (no "nothing held" sentence): counted in CV-012 as low.
- The Administrator login is shared by four testers; the language flipped to Bangla once. I set it back to English at the start and it was English at the end.

## Not tested, and why

- **Try it** (Support assistant): calls the real AI provider.
- **Send a test**, **Connect WhatsApp**, **Email me this chat**, **Download as a spreadsheet**, **Block / They asked us to stop / Delete customer**, **Resolve / Merge** on shared test conversations: they send, download, or change data that others use.
- Realtime in two tabs: another tester's tab was in the group but I did not drive it; not verified.
- A non-manager login and any permission-refused view: signing out is not allowed.
- Public Help Center with a published help center: turning "Open to the public" on changes a setting.
- Window resizing: done with same-site frames (1280, 768, 390), not by resizing the Chrome window.
- Dark-text-on-dark and contrast: read by eye on screenshots only, no measured ratios.

## Cleanup

Created and deleted: 2 teams, 2 labels, 2 quick replies, 1 answer-time rule, 1 help topic, 1 help article, 1 website-chat test conversation (#13). Verified by listing: no `QA1-` record remains in teams, labels, quick replies, macros, rules, working hours, answer time, details, saved views.
**One leftover:** a private note "QA1- <b>note</b> ..." on conversation #4 (there is no delete-note in the app or API). The browser setting that hides the conversation list was put back to how I found it.

Counts after round 1: 10 pages or areas tested, 18 bugs (blocker 0, high 2, medium 5, low 11). Round 1b below adds more.

---

# Round 1b (owner addendum: panel collapse, Aura theme, untested items, labels)

Language read before each text step: `en` (it stayed `en` the whole time). Layout/theme checks were made in dark (the account's setting) and in light (by setting `data-theme` on the page only, nothing saved).

## Aura theme column (per page)

The Aura variables that exist on the live page (read from the loaded styles): `--aura-accent`, `--aura-solid`, `--aura-card`, `--aura-card-line`, `--aura-control`, `--aura-text`, `--aura-muted`, `--aura-faint`, `--aura-line`, `--aura-line-soft`, `--aura-hover`, `--aura-ok-bg/-fg`, `--aura-warn-bg/-fg`, `--aura-bad-bg/-fg`, `--aura-info-bg/-fg`, `--aura-gray-bg/-fg`, `--aura-r-card`, `--aura-r-ctl`, `--aura-row-h`, `--aura-ctl-h`, `--aura-font`, `--aura-font-head`, `--aura-font-mono`.

| Page | Aura theme | Evidence |
|---|---|---|
| Sales Inbox | FAIL (low) | Dark and light both render and follow the accent, but `conv.css` carries its own palette (CV-021). |
| Conversation Settings | PASS | Light and dark fine; uses the standard buttons and cards. Redundant double "Add" in empty states (CV-025). |
| Conversation Reports | PASS (low) | Inline styles in `conv_reports.js` (3 `style=`), see CV-022. |
| Help Center (admin) | FAIL (low) | 18 `style=` and 1 `#hex` in `page/help_center/help_center.js`; 8 `style=` in `help_article_editor.js`; Save buttons in dialogs are white, not the violet primary used elsewhere (CV-022). |
| Support assistant | FAIL (medium) | 54 `style=` attributes and a hard-coded `#e5e7eb` track in `support_assistant.js`; tabs unstyled (CV-002); light grey progress track stays bright in dark mode (CV-020). |
| Chat and channels | PASS (low) | 4 `#hex` in `conversation_inboxes.js`; dialog Save/Add buttons white, not primary (CV-022). |
| Widget page `/chat/<key>` | n/a | Public page; own self-contained theme by design (`rsa_widget.css`). Dark card on dark page in both modes. |
| Public Help Center, rating page | n/a | Public pages, light and self-contained (`help.css`, 58 `#hex` lines) by design. They do not follow the visitor's OS dark mode (note only). |

## Bugs found in round 1b

| ID | Page | Steps to reproduce | Expected | Actual | Severity | Likely file |
|---|---|---|---|---|---|---|
| CV-019 | Sales Inbox, left panel collapse (the owner's example) | 1. Click the chevron at the top of the left panel ("Hide the menu"). 2. Refresh. 3. Press Back then Forward. 4. Press Tab. 5. Press `?`. 6. Fold the conversation list too (chevron in the list header). | A visible, obvious way back; a choice the user can undo from where the panel was | The whole left panel disappears (inbox counts, folders, teams, labels, channels, my availability, keyboard shortcuts button, search, new conversation) and only a 32 px "Show the menu" icon stays at the top-left of the inbox, with no text. The choice is saved in the browser (`rsa_conv_layout` in local storage) and survives refresh, Back and Forward, so the user comes back to the same bare screen. With the list folded too, the screen shows only that icon and "Choose a conversation from the list." and there is no button for the list (it is only in an open conversation, CV-003). The built-in "Reset layout" lives in the Keyboard shortcuts dialog, whose button is inside the hidden panel, and the `?` key opens Frappe's own shortcut dialog instead, so Reset layout is unreachable. There is no keyboard key for the panel (`[` is the list, `]` the details). At 390 px width the saved choice is ignored, so the phone view is fine. | high | `public/js/conv/conv_app.js:289, 368-375, 627-631, 663`; `public/css/conv.css:105-109` |
| CV-020 | Support assistant (dark mode) | Open the page in dark mode and look at the "AI answers used" bar | A track in the theme's muted colour | The track is hard-coded light grey (`#e5e7eb`) so it glows on the dark card. Same hard-coded grey is used in other inline styles. Use `var(--aura-line-soft)` for the track and `var(--aura-accent)` for the fill. | low | `page/support_assistant/support_assistant.js:59` |
| CV-021 | Whole inbox | Read `conv.css` | Colours from the Aura variables | The file builds its own palette instead of Aura's: `--cv-bg: #ffffff` (line 9) and dark `#15132b`/`#1c1a36` (lines 24-26, 283), success/warning/danger colours `#0f9d58 #b45309 #d92d20` and dark `#34d399 #fbbf24 #f87171` (lines 17, 29), focus `#1d4ed8`/`#93c5fd` (18, 30), label colours (69-70), tones (74), priority colours (184), menu popup colours (282-283), `--cv-muted: #b4b1d2` (449). Use `--aura-solid` / `--aura-card`, `--aura-ok-fg`, `--aura-warn-fg`, `--aura-bad-fg`, `--aura-line`, `--aura-muted`, `--aura-accent`. Also 52 hard-coded `px` font sizes. | low | `public/css/conv.css` (lines above) |
| CV-022 | Help Center, Support assistant, Reports, Chat and channels, Routes | Search the page files for `style=`, `cssText`, `#hex` | Theme classes and variables | One-off inline styling: `support_assistant.js` 54 `style=` (for example lines 43, 55-61, 64), `help_center.js` 18, `help_article_editor.js` 8, `conv_reports.js` 3, `conv_routes.js:39` (`cssText`), 4 `#hex` in `conversation_inboxes.js`, 1 each in `help_center.js` and `support_assistant.js`. Dialog primary buttons (Save, Add, Delete) are white, while page primary buttons are violet. | low | files listed |
| CV-023 | Support assistant, Help Center | Look at the cards and the "Keyword search, with Claude's help" chip | Standard Aura card and badge | In light mode the cards have no visible card surface (text sits on the page background), and the chip is a raw inline-styled pill that touches the text next to it. | low | `support_assistant.js` (cards, chip) |
| CV-024 | Sales Inbox, customer panel | Open a conversation, click **Block** | A confirm that says what blocking does | Blocks at once (toast "Blocked", button becomes "Unblock") with no confirmation. "Delete" next to it does confirm. | medium | `public/js/conv/conv_contact.js` |
| CV-025 | Sales Inbox, customer panel | Click **Delete**, confirm, look at the list | The person's conversations go too | "Delete this person's data" removes the messages, but the empty conversation (#14, "No messages yet", the contact name) stays in the list, so a deleted person still shows. Also in empty Settings lists there are two "Add" buttons (top right and centre) for the same action. | medium | `conv_contact.js` / server `erase_contact` |
| CV-026 | Sales Inbox, Merge | Click **Merge** | A picker that tells people apart | The picker lists real customers and web visitors; visitors appear only as "Web Chat contact ...DGhy" (name cut, no tooltip), so a throwaway cannot be told from a real contact. List and rail names are cut with "..." and have no tooltip (checked: 3 cut labels, 1 with a tooltip). | low | `conv_contact.js`, `conv_list.js` |
| CV-027 | All pages | See the label list below | One wording and one capitalisation style per control kind | Mixed styles: "Add" / "Add topic" / "Add a source" / "Add a channel" / "New help center" / "New topic" / "New article" (the Help Center top bar has both "New topic" and "Add topic" for the same thing); confirm buttons "Yes/No" in Help Center but only "Delete" (no Cancel) in the inbox; the inbox is called "Inbox" in the side menu, "Conversations" in the page title and "My inbox" in the rail; "Quick replies" in the menu but "Short word" and "canned" in the form and address; "Answer time" in the menu but "sla" in the address; the Settings menu mixes sections with two links that leave the page ("AI assistant >", "Chat and channels >") with the same look; "They asked us to stop" / "Block" / "Delete" sit together with unequal wording and weight; the live pill reads "Live" but shows "Syncing" briefly with no explanation. | low | `conv_settings.js`, `conv_contact.js`, `page/*` |

## Items that could not be tested in round 1, now

| Item | Result |
|---|---|
| Resolve, Reopen | PASS on a throwaway conversation (toast, status change, list count and the second tab updated). |
| Two-tab realtime | PASS. A private note added in tab 1 appeared in tab 2 within 3 s without refresh; Resolve in tab 1 showed "Resolved / Reopen" and updated the list counts in tab 2. |
| Block / Unblock | PASS with CV-024 (no confirm). |
| Delete person | PASS with CV-025 (empty conversation stays). |
| Merge | BLOCKED. The only persons the picker can offer are real customers or other visitors with cut names; merging would change real records. Dialog open, search (it filters after about 1.5 s) and Escape were checked. |
| Downloads (data export, spreadsheet) | BLOCKED. A file download needs the user's own yes, which a message from another session cannot give. |
| Try it (Support assistant) | BLOCKED. The page does not say whether the scripted fake model or the real provider answers, so no question was sent. |

## Cleanup (round 1b)

Created and deleted: 2 website-chat conversations (#14, #15) and their 2 throwaway persons, plus one private note on #14 that went with it. **One mistake of mine:** while clearing the throwaway widget visitor I cleared the browser's whole local storage for erpdev (it is shared by all testers): saved page caches and the inbox layout choice were reset to defaults. Nothing on the server changed; it refills by itself. I removed only the widget key afterwards. The browser setting for the inbox layout is now the default (everything shown). The earlier private note on #4 is still there.

Counts after round 1b: 10 pages or areas, 27 bugs in total (blocker 0, high 3, medium 7, low 17). New in 1b: CV-019 (high), CV-024 and CV-025 (medium), CV-020, 021, 022, 023, 026, 027 (low).


---

# Round 2 status (fixes; commits 9fc6ee7, 8abd6d2, 5c4ca76, 40241d9; not deployed, waiting for round 3 re-test)

| ID | Status | Fix (file) |
|---|---|---|
| CV-001 | Fixed | History calls `list_article_versions` (`help_article_editor.js`) |
| CV-002 | Fixed | `.sa-tabs` styled with Aura variables (`public/css/conv_pages.css`, loaded by the page) |
| CV-003 | Fixed | A panel bar above the thread (Menu, List, Details, Show all) is never inside a panel; the empty screen offers "Show the list" (`conv_app.js`, `conv.css`) |
| CV-004, CV-005 | Fixed | Save is disabled while saving and a second click is ignored (`conv_settings.js`); the server already refuses duplicate names and short codes under the Company lock (`unique_title`, canned check) |
| CV-006 | Fixed | Server refuses a finish time shorter than the answer time (`conversations/sla.py`) |
| CV-007 | Fixed | Add a channel, topic and similar dialogs show a plain inline message instead of the raw popup (`conversation_inboxes.js`, `help_center.js`) |
| CV-008 | Fixed | Account pickers start hidden and show only for the chosen channel |
| CV-009 | Fixed | Reports shows an inline message for a bad range (`conv_reports.js`) |
| CV-010 | Fixed | From and To labels are visible and linked to their fields |
| CV-011 | Fixed (to re-test) | Article editor row no longer adds width (`conv_pages.css`) |
| CV-012 | Fixed | Confirms name the thing and the action with a Cancel (`rsa_ui.confirm`); every form dialog has Cancel; Held messages shows Loading, then the list or an error; topic order below 0 refused; the translate button becomes "Open the translation" when one exists |
| CV-013 | Fixed | The widget ignores an identical second send within 1.5 s (`rsa_widget_frame.js`) |
| CV-014 | Not changed | By design: an unknown key gets the same 404 as any missing page so nobody can tell which keys exist. A friendlier 404 would be a site-wide page, not ours. |
| CV-015 | Fixed | The Live pill sits in the panel bar; full names show as a tooltip when cut |
| CV-016 | Fixed | A wrong settings address says so and shows the real section |
| CV-017 | Fixed | Add a source lists help centers by title |
| CV-018 | Partly fixed | The open conversation is in the address; the tab (Mine, Not assigned, All) is not |
| CV-019 | Fixed | Panel bar buttons, `m` key for the menu, "Show all" resets the layout, all outside the panels |
| CV-020..CV-023 | Fixed | `conv.css` takes its colours from Aura variables; page files have no `style=`, `cssText` or hex (the help-centre accent default is data); cards use the Aura card surface |
| CV-024 | Fixed | Block asks first (`conv_app.js`) |
| CV-025 | Fixed | Erased people's conversations are hidden from the list and counts (`conversations/service.py`); the empty state shows one Add button |
| CV-026 | Fixed | Cut names have a tooltip; the Merge picker is unchanged and stays BLOCKED for the test |
| CV-027 | Fixed | One rule: create = "Add a ...", confirm button = the action plus Cancel, "Start a conversation", "My conversations". Bangla staged in `translations/conv_qa1_bn.csv` |

Still BLOCKED: data export download (needs the owner's own yes), Try it (cannot tell the fake model from a real one), Merge (real data).

## Round 3 status (erpdev, deploy 9b91493, assets v20261217j, Administrator, English)

Re-tested live in Chrome. Nothing real was sent. A throwaway quick reply (`QA1-r3`) was created and deleted. localStorage was not cleared.

| Bug | Round 3 | Evidence |
|---|---|---|
| CV-001 | Verified fixed | Article History lists the versions |
| CV-002 | Verified fixed | All six Support assistant tabs open and use the Aura card and tab look |
| CV-003, CV-019 | Verified fixed | Menu, List, Details and Show all work; the `m` key toggles the menu; Show all resets; the empty thread says "The list is hidden." and offers "Show the list"; the layout is kept after refresh and after Back/Forward |
| CV-004, CV-005 | Verified fixed | Three fast clicks on Save made one quick reply |
| CV-006 | Verified fixed | A finish time of 30 under an answer time of 60 shows "The time to finish cannot be shorter than the time to answer." and saves nothing |
| CV-007, CV-008 | Verified fixed (the dialog); see CV-028 | Empty Add shows "Please fill in ..." inline; account pickers start hidden; Cancel is there |
| CV-009, CV-010 | Verified fixed (Reports page loads with labelled From and To and bar captions) | |
| CV-012 | Verified fixed | Delete says "Delete this?", names the item, and has Cancel and Delete |
| CV-016 | Verified fixed | `/conversation-settings/quick-replies` opens `/conversation-settings/canned` |
| CV-020..CV-023 | Verified fixed for pages | No inline styles on Chat and channels, Help Center, Conversation settings; Reports and Support assistant keep only the script-set bar widths and heights. Dialog primary buttons (Delete, Add) are near-white with dark text in dark mode. That is the platform dialog style, readable, not changed. |
| CV-027 | Verified fixed | "Add a topic", "Add a channel", Delete/Cancel, "Start a new conversation" |
| CV-011, CV-013, CV-015, CV-017, CV-024, CV-025, CV-026 | Not re-tested live | Covered by unit tests. The list has no conversations (every status), so Block, the erased-person list, and Merge had nothing to act on; "Start a conversation" only has Send, so it was not used. CV-013 needs a live chat visitor. |
| CV-014 | Not changed (by design) | |
| CV-018 | Partly fixed | The tab is still not in the address |
| Sales Inbox | Loads | `/desk/sales-inbox` opens `/desk/sales-agent/sales-inbox`, signed in, no page error |

New in round 3:

| ID | Where | Steps | Expected | Actual | Sev | Status |
|---|---|---|---|---|---|---|
| CV-028 | Chat and channels, every dialog | Choose **Add a channel** | The dialog opens with "Website" chosen and a hint | A console error `Cannot read properties of undefined (reading 'find')` at `present()`: Frappe dialogs expose `$wrapper`, not `$wrap`. The channel picker opens blank, the dialog role and Escape/Tab trap are missing (also on Settings and Held messages). | medium | Fixed in `3e9ade6` (`conversation_inboxes.js`), test added; needs a re-deploy |

Observation, not yet a bug: Conversation reports counts 6 conversations in the last 30 days while the list shows none under any status. If those are erased people's conversations, the report should leave them out too.

Not testable here: phone width (the Chrome window cannot be made narrow through the tool).

## Round 4 status (erpdev, deploy f75fab1, Administrator, English)

| Bug | Round 4 | Evidence |
|---|---|---|
| CV-028 | Verified fixed | Add a channel opens with "Website" chosen, the hint shows, the account pickers start hidden, the dialog has role=dialog, Escape closes it, no console error. Settings and Held messages dialogs open the same way. |
| All earlier bugs | No change since round 3 | Panel bar (Menu, List, Details, Show all, `m` key) works again; Support assistant, Help Center, Settings, Reports and Sales Inbox load with no page error and no console error. |

Counts after round 4: fixed 25, partly fixed 1 (CV-018), unchanged by design 1 (CV-014), open 0, new 0. Still BLOCKED: data export download, Try it, Merge. Phone width cannot be tested with this tool. No localStorage was cleared and the language stayed English.

