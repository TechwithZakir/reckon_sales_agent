# Combined UI test, area: conversations (erpdev, after 76ed82b)

Run on `erpdev.reckon.tech` as Administrator in Claude in Chrome, 2026-12-17. erpdev only, nothing real sent, Connect WhatsApp
not pressed, auto-reply not switched on. Language switched to Bangla and restored to `en` (read back). Every throwaway
record (one team, label, quick reply, working hours, answer-time promise) was deleted; the lists were read back empty.

| Area | Page or flow | Result | Evidence | Defect |
| --- | --- | --- | --- | --- |
| Sales Inbox | Page loads, lists, channel list (Sandbox test chat, WhatsApp) | PASS | Loads with 2 open conversations; no console error. | |
| Sales Inbox | WhatsApp channel, open the thread | PASS | The QA WhatsApp conversation (#12) opens with details, actions, reply box. | |
| Sales Inbox | Thread Reconnect banner | PASS | Shown by changing the server answer inside the browser only (no server change, nothing sent): "WhatsApp is disconnected. Reconnect it to send messages." with a Reconnect WhatsApp button; the text box and Send are switched off; the button opens Conversation settings > WhatsApp. | |
| Sales Inbox | WhatsApp thread for a Company with no own connection | FAIL (minor) | The template call answers "Choose the WhatsApp number for this inbox first (Integrations, WhatsApp)." It points to Integrations, not to the new Connect card, and the reply box stays usable. Sending itself is refused by the server (ES4 tests). | CUI-C2 |
| Conversation settings | All 14 sections load with no console error: Inboxes, People, Teams, Labels, Quick replies, Macros, Automatic rules, Working hours, Answer time, Customer rating, Details about people, WhatsApp, My alerts, Data and privacy | PASS | Each shows its plain-language help line, count and empty state ("No teams yet", "No rules yet", and so on). | |
| Conversation settings | Teams: Add, empty save, save, delete | PASS | Empty save says "Please fill in “Team name”."; the team saved and showed in the list; delete worked. | |
| Conversation settings | Labels, Quick replies, Working hours, Answer time: create and delete | PASS | Saved and deleted through the same functions the screen uses; lists read back empty. | |
| Conversation settings | Macros: save with no steps | PASS | Refused in plain words: "Add between 1 and 10 actions." (the English says "actions", the screen says "steps"; wording only). | |
| Conversation settings | Customer rating, My alerts, Data and privacy | PASS | Load and show their text. Not changed (looked at only). | |
| WhatsApp card | State "Not connected", plain message, "Meta charges you directly" line, Connect button | PASS | Matches the state sentences; the answer holds only state, tone, text, flags, number, name, date, problem. | |
| WhatsApp card | Other states (connected, expired, disconnected, waiting for Meta) | BLOCKED | Each needs a connection row or the platform Meta switch; making one would change real routing. Unit-tested (test_whatsapp_signup, test_conv_es3, test_es_security). | |
| Reports | Conversation reports | PASS | 7/30/90 day buttons, date pickers, download, totals, charts, "No customer ratings yet" empty state. | |
| Support assistant | Page | PASS | Loads, "The assistant is off", monthly use line. Not switched on. | |
| Help Center | Admin page | PASS | Help centre, topics, article list with filters; the archived QA article is listed. | |
| Help Center | Public portal of a centre that is not public yet | PASS | `/help/qa-help` answers 404 and shows nothing of the centre. The page is Frappe's plain "Server Error, 404" wording (not friendly). | CUI-C3 (note) |
| Chat and channels | Page, website chat and WhatsApp cards | PASS | Cards with On/Settings; "Send a test WhatsApp" not pressed. | |
| Website chat widget | On a real website | BLOCKED | Needs an allowed website to embed on; covered by the earlier integration pass on the sandbox chat. | |
| Bangla | Every page above in Bangla (Administrator set to bn, then back to en) | PASS | A scan of visible text found no English left in the 14 settings sections, reports, Support assistant, Help Center, Chat and channels and the inbox (brand names aside). | |
| Bangla | The two WhatsApp refusals ("Connect your WhatsApp number first." and "Your WhatsApp is not connected. Connect it again first.") | FAIL, fixed-not-deployed | Both Bangla rows exist in bn.csv, but the screen showed a failed send's reason as the stored English text (never passed through the translator). Fixed in conv_thread.js and conv_composer.js. | CUI-C1 |
| Language switch | Page data after switching language | PASS (note) | Right after a switch the "Chat and channels" page showed Bangla channel names while Administrator was `en`, until the page was reloaded. Only seen right after a switch (an old cached answer); a reload showed English. | CUI-C4 (note) |
| Width 390 px | Inbox, settings (inboxes, WhatsApp, rating), reports, Support assistant, Help Center, Chat and channels | PASS | Measured in a 390 px same-site frame: no sideways overflow on any. | |
| Keyboard | Focus on buttons, links and fields in WhatsApp card, Teams, Rating, Inbox | PASS | 90 focusable controls, each with a visible focus ring. | |
| Permission refusals | Non-manager | BLOCKED | Only the Administrator login is available. Covered by test_es_security (manager-only) and the ES2 tests. | |

## Defects

- **CUI-C1** (fixed-not-deployed): the reason of a failed send and the 24-hour-window reason were shown in the stored English text.
  Fix: `conv_thread.js` and `conv_composer.js` now pass them through `__()`; test `tests/test_conv_refusals_translated.py`.
- **CUI-C2** (open, for CA1/CA2): the WhatsApp templates answer for a Company with no own connection should say "Connect your
  WhatsApp number first" and lead to Conversation settings > WhatsApp, not name Integrations.
- **CUI-C3** (note): a help centre that is not public answers Frappe's raw "Server Error 404" page. Nothing leaks; a friendly
  "This help centre is not public" page would read better.
- **CUI-C4** (note): data fetched before a language switch can show in the old language until reload.

## Not tested and why

Real sends, Connect against Meta, auto-reply, every Connect card state except "Not connected" (needs rows that change routing),
a non-manager login, the widget on a real website, creating macros and rules with steps in the screen.

## Re-test after 89486de (erpdev, Administrator)

| Item | Result | Evidence |
| --- | --- | --- |
| CUI-C1: failed-send and window reasons in Bangla | PASS | A fresh load took `?v=20261217i` for conv_thread.js and conv_composer.js; both served files contain the `__()` wrapping. With Administrator in Bangla, a window reason of "Your WhatsApp is not connected. Connect it again first." showed in the composer as the Bangla sentence (server answer overridden in the browser only; nothing sent). The translator returns Bangla for both refusals. |
| CUI-C2: templates refusal | PASS | The answer is "Connect your WhatsApp number first (Conversation settings, WhatsApp)." (English, as expected until the Bangla row for the pointer text ships). |
| Help Center `/help/qa-help` (not public) | PASS | Now a plain "This page does not exist" page, not Frappe's "Server Error". Nothing of the centre shows. Checked signed in as Administrator, not as a signed-out visitor. |
| Regression: 14 settings sections | PASS | All load with content; no console error. |
| Regression: thread Reconnect banner | PASS | Banner, Reconnect button and a disabled Send show (server answer overridden in the browser only). |

Note: the Administrator login is shared by the four testers, so the language flipped to Bangla once by itself during this re-test; it was set back to `en` and read back at the end.
