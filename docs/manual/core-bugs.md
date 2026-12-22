# Core chapter: bugs and findings

Tested on the sandbox `https://erpdev.reckon.tech` (1440 px wide, plus 390 px phone width for Home, Get started, Meetings
and Inbox), as System Admin. Console errors and failed requests were watched on every page: none were raised on any of
the five pages. Severity: low, medium, high.

| Id | Page | Steps | Expected | Actual | Severity | Status |
|----|------|-------|----------|--------|----------|--------|
| C-1 | Home, Get started, Inbox | Open any of these pages for the first time in a browser (no saved "tour seen" flag) | One welcome tour window | Two identical "Welcome to your AI sales team" windows opened on top of each other (the route change and the page-ready timer both started the tour) | low | **Fixed**: `rsa_lists.js` now opens one tour at a time; source check added to `tests/test_guided_ui.py` |
| C-2 | Inbox | Open Inbox; click All conversations, Waiting for a reply, or set the status to All statuses | The 14 web chat and WhatsApp conversations that Home ("14 leads wrote last", the blue Conversations button) reports | Every view shows 0 conversations (Mine 0, Not assigned 0, All 0). The page asks the new conversation list, which returns no rows, while Home and the chat button read the older chat threads. | high | **Fixed** in `4ce2cb7`. Cause: Home counts leads from the chat messages, the Inbox lists conversation records, and the earlier backfill only filled conversations that already existed, so a lead with messages and no conversation was never placed. The backfill now creates one per such lead of the same Company (new patch `place_leads_without_conversation`). Needs a deploy and `bench migrate`; then re-check the Inbox on erpdev. |
| C-3 | Inbox | Click the Mentions folder | An empty list, or the mentions | Red message "One of the filters is not available." with a Try again button | medium | Not fixed (conversation filters belong to the Conversations chapter) |
| C-4 | Home | Look at the agent cards at 1440 px wide | Titles and button labels stay whole | Card titles break in the middle of a word ("Conversa-tions", "Governan-ce") and the "Details" button breaks into "Detail-s" on narrow cards | low | Not fixed (shared stylesheet, layout change needs a visual check) |
| C-5 | Home vs Sales Analytics | Compare the pipeline on Home with Pipeline on Sales Analytics (30 days) | Same numbers or a note why they differ | Home: Replied 20. Analytics: Replied 0, while Contacted is 14 and "Outreach" at the top is 0. Home counts all time and every lead that wrote in; Analytics counts the chosen period and replies to outreach. The screens do not say so. | low | Not fixed: wording only; suggest adding "all time" to Home's pipeline heading |
| C-6 | Home, Needs you today | Open "Review leads" | Each business listed once | "Aristopharma Ltd." and "Army Pharma Limited" each appear twice (different lead numbers, same website). Every row also says "The AI could not review this lead. The AI service has no credit left", while the campaign below says "The AI service did not accept the key". | low | Not fixed: test data duplicates and the sandbox AI account state, not a page defect. The two different AI messages for one problem may confuse users. |
| C-7 | Get started | Open the page when every step is done | "Done" tags readable | In the dark theme the "Done" tag on each step is dark green on a dark background and is hard to read. In the light theme (used for the manual screenshots) it reads well | low | Not fixed (dark theme only) |
| C-8 | Home, all pages | First visit | Help hint does not cover content | The grey "New here? Press Help on any page for a short guide." message covers the bottom right corner of the page until it is closed | low | Not fixed (it can be closed with the X) |

## Not tested, and why
- **Send me today's digest**, **Run agents now**, **Turn on / off autopilot**, **Save** (autopilot settings), the
  "Conversations on autopilot" switch, **Accept the AI's suggestions**, lead **Approve / Reject**, **Approve and launch the
  pilot**, call outcome buttons, **Call via office phone / Start calling**: each one sends email, spends AI budget, changes a
  shared setting or launches work (rule: never press). Described from the labels and the code.
- **Get started** steps: **Read my website**, **Start research**, **Draft facts**, **Approve ticked facts**, **Save and
  continue**, **Use Smart Sources**, **Turn on autopilot**. All six steps are already done on this site, and pressing them
  would change the shared business profile. Only the screens were opened.
- **Meetings**: the page has no meetings on the sandbox, so booking, the time buttons, What happened? buttons, Reschedule,
  Cancel, the details window and the calendar links could not be reached. **Save** in New meeting was not pressed (it books a
  meeting and creates a CRM task). The checks for missing Lead and Starts on were tested.
- **Inbox**: no conversation exists in the new list (C-2), so opening a conversation, replying, assigning, notes and macros
  could not be tested. Replying would also send a real message.
- A signed-in user with a salesperson role (the two-step "Welcome to the sales team" version of Get started and the
  "only my calls" view): only the System Admin account was available.

## Test records created
None. No `MAN-core` record was created (the test only read data and opened forms).


## Light theme retake

All screenshots were retaken in the light theme. Nothing new looked wrong. The only difference found is C-7, which now affects the dark theme only. The help hint (C-8) is a dark box in the light theme, so it stands out more.

## Records created (for later clean-up)

All on erpdev.reckon.tech, made through the normal screens. Nothing was sent or approved, and no AI credit was used. Nothing was deleted.

| Record | Name | How |
|---|---|---|
| Sales Prospect | PROS-001644, "MAN-core Rose Textiles Ltd" (rose@example.com, +8801000000001) | New Sales Prospect form |
| Sales Prospect | PROS-001645, "MAN-core Blue Pharma Ltd" (blue@example.com, +8801000000002) | New Sales Prospect form |
| Sales Prospect | PROS-001646, "MAN-core Green Foods Ltd" (green@example.com, +8801000000003) | New Sales Prospect form |
| Sales Meeting (+ its calendar Event and CRM task) | Tue 22 Dec 10:00, Wed 23 Dec 15:00, Thu 24 Dec 11:30, one for each prospect above | Meetings, New meeting, Save |

Inbox stayed empty: a conversation cannot be created from the screen without sending a message, and the new list shows no rows anyway (C-2), so I did not fake rows in the database. The Inbox screenshots still show the empty list. (The earlier line "no MAN-core records were created" no longer applies.)
