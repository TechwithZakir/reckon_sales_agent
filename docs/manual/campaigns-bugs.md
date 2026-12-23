# Campaigns chapter: bugs and findings

Tested on the sandbox `https://erpdev.reckon.tech` as System Admin, desktop 1440 px and phone 390 px. Screenshots retaken in the light theme. Sending is
switched off on the sandbox. No console errors on any page; the only failed request was the expected 417 when a bad value
was saved (see C-11).

| Id | Page | Steps | Expected | Actual | Severity | Status |
|---|---|---|---|---|---|---|
| C-01 | Message templates (library) | Open `sales-templates` | Heading and buttons have a margin like the other pages | The heading touched the left edge and the New template button was cut off at the right edge | Low | **Fixed** in `sales_templates.css` (side padding on `.tb`); not re-checked live until the next deploy |
| C-02 | Campaigns, Campaigns tab, phone width | Open the Campaigns tab at 390 px | Each number labelled | Column headings are hidden below 900 px and the rows scroll sideways, so Sent / Opened / Clicked / Replied / Bounced / People show as bare numbers and are cut off | Medium | Not fixed (layout design for the whole Studio; see `campaign_studio.css` lines 60 to 64 and 144 to 147) |
| C-03 | Every page, wizard | Look at the bottom left of any page, for example step 3 of New campaign | Nothing covers page content | The floating Conversations button covers the Back button and the last lines of the page | Low | **Fixed** 2026-12-23: the floating button is gone; waiting conversations show as a count beside Inbox and as an alert (`sales_dock.js`) |
| C-04 | Messages sent (list and New form) | Open the list, press Create or Add Sales Outreach Message | A form people can fill in, or no Create button | The form shows only Company, Channel and Status, has no Save button and cannot be filled in. The page title is "Sales Outreach Message", while the menu says "Messages sent". Messages are made only by campaigns, so the button leads nowhere | Low | **Fixed** in `1ef4a87` (owner decision: hide the button; the list hides Add and the new-record form returns to the list; test `tests/test_manual_hidden_fields.py`). Needs a deploy. Cause: `sales_outreach_message.js` calls `frm.set_read_only()` for new records |
| C-05 | New campaign, step 2 and step 4 | Choose an audience that has 0 people, finish the wizard, Create draft | A warning that nobody would receive it | The summary only shows "(0 people)" and the draft is created | Low | Not fixed (suggest a warning) |
| C-06 | Campaign, Check content | Open a draft campaign, press Check content | The AI claim check runs | "AI claim check could not run: The AI service did not accept the key. Ask your administrator to check it in Integrations." This is the sandbox AI key, not an app fault; the message is clear | Info | Environment, not a bug |
| C-07 | New template dialog | Open New template | Name marked as required | The Name label has no red star, but pressing Create empty shows "Give the template a name." (New audience marks Name with a red star; the signup form name has no star either) | Low | Not fixed |
| C-08 | Template preview | Preview a template | Footer in the same font as the rest | The footer line "Your business name and address, and an unsubscribe link, are added here when it is sent." is drawn in a serif font | Low (cosmetic) | Not fixed |
| C-09 | Signup forms and lists, Import | Open Import | A styled file picker | The CSV chooser is the browser's plain "Choose File" control | Low (cosmetic) | Not fixed |
| C-10 | Signup forms and lists, Clean list | Open Clean list | Each address once | `info@aristopharma.com` and `info@bmtf.com.bd` appear twice in the Risky list (two different lead records with the same address). The "19 addresses" total counts both | Low | Not fixed, belongs to Find customers (duplicate leads); recorded for the owner |
| C-11 | Do-not-contact list, New | Save with Value `not-an-email` | A friendly message | "not-an-email is not a valid email." is shown (good). The server logs a 417 response, which is normal for a validation message | Info | Works as designed |
| C-12 | Do-not-contact list, form | Open a saved entry | Technical fields hidden | The form shows Display Value and Value Hash (read only). The list correctly shows only the masked value. The full address is visible on the form for managers | Info | Works as designed; Value Hash could be hidden from business users |
| C-13 | Message templates, builder, right panel (light theme) | Open a template; look at Subject lines · A/B test | Subject line readable | In the light theme the subject line row had a dark navy background with dark text, almost unreadable (the CSS used the "text on accent" colour as a background) | Medium | Fixed in `sales_templates.css` (row now uses the card colour and text colour); not yet checked live, needs a deploy |

## Not tested, and why
- Campaign buttons that change state or can lead to sending: **Submit for approval**, **Approve and start**, **Pause**,
  **Write drafts now**, **Add new people**, **Export CSV** (download), and **Create and submit for approval** in the wizard.
  A draft was created with **Create draft**, nothing was submitted.
- **Copilot & Autopilot**: Off / Assist / Auto-send, Sending window **Save** and the two Tracking boxes change a setting shared by
  every user; only described.
- Audiences: **Delete**, and saving an edit; **Start a campaign** only described. **Count again** was pressed on one audience: no message appeared.
- Signup forms: **Published** status and **Delete**, real signups from the public page (the public address of a draft form answered with a redirect, status 301, not a page).
  Segments: **Tag everyone in it**, **Delete**. Import: **Import 1 row** and Google Sheet link (no real sheet). Clean list:
  **Check new addresses** and **Check everyone again** (look up domains for all shared leads). Developers: Copy buttons; saving a webhook
  (needs a public https address).
- Automations: **Switch on**, **Enrol a segment**, enrol by hand, **Edit (switch off)** (needs an active automation); the People tab is empty.
- Templates: **Approve**, **Send test**, **Retire**, **Use in campaign**, the AI buttons (AI key not accepted), WhatsApp and
  LinkedIn starters, and drag and drop of blocks (blocks were added by click only).
- Messages sent: the list is empty because sending is off, so a record form and the Approve button could not be opened.
- Keyboard: Escape closes dialogs and Ctrl+S saves forms; full Tab-order testing was not done.
- Roles: only System Admin was used; the other roles were not tried.

## Records created (all test data, to be cleaned up by the owner)
- Campaign `CAMP-01623` "MAN-campaigns Spring test" (Draft, never submitted)
- Audience "MAN-campaigns Customers audience" (Customers, 0 people)
- Signup form "MAN-campaigns Signup form" (Draft, not published)
- Segment "MAN-campaigns Segment" (opened an email in the last 30 days, 0 people)
- Automation `AUTO-01629` "MAN-campaigns Welcome flow" (Draft, never switched on)
- Message template `TPL-01630` "MAN-campaigns Welcome email" (Draft, not approved)
- Do-not-contact entry `DNC-01631` (the address man-campaigns-test@example.com, test domain)
- Added for the light-theme retake: do-not-contact entries `DNC-01639` (man-campaigns-optout@example.com), `DNC-01640` (fake phone +1 555 555 0101), `DNC-01641` (man-campaigns-bounce@example.com)
- Added for the light-theme retake: message templates `TPL-01642` "MAN-campaigns Follow-up text" (SMS, Draft) and `TPL-01643` "MAN-campaigns Meeting reminder" (WhatsApp, Draft)
- Still empty, and cannot be filled from the screen: Messages sent (new records are read-only, see C-04; real records appear only when sending is on) and Recipients (needs sent messages). The chapter text keeps those remarks.
