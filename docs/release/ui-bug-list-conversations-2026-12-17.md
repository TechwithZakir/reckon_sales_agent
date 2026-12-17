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

Counts: 10 pages or areas tested, 18 bugs (blocker 0, high 2, medium 5, low 11).
