# Bugs and observations: chapter advanced-1

Site: sandbox `https://erpdev.reckon.tech`, signed in as System Admin, 20 Dec 2026, desktop 1440 px and phone 390 px.

| ID | Page | Steps | Expected | Actual | Severity | Status |
|----|------|-------|----------|--------|----------|--------|
| A1-01 | Sales Campaign, New | Open Campaigns > Add Sales Campaign, type a name, Save | The form starts with the two example steps (first email and a follow-up after 4 days) | Frappe adds one blank row to the required Steps table, so the "no rows yet" check never ran. Only a blank row showed, and Save failed with "Step No / Subject Template / Body Template is required in every row" | Medium (a new campaign could not be saved without typing a step by hand) | **Fixed** in `sales_campaign.js` (blank rows now count as empty); test `tests/test_campaign_form_defaults.py`. Needs a deploy to show on the site. |
| A1-02 | Sales Campaign Member (record) | Open any member | Internal keys are not shown to people | "Idempotency Key" and "Unsubscribe Token" are shown in full to every role that can read members. The token belongs in the person's unsubscribe link | Medium (information exposure, inside the company) | **Fixed** in `4ce2cb7`: both fields are on permission level 1 (read by System Manager and Reckon Vendor Superuser only); test `tests/test_manual_hidden_fields.py`. Needs a deploy and `bench migrate`. |
| A1-03 | Sales Communication Event (record) | Open any event | Technical identifiers hidden or tucked away | "Provider Message Id" and "Idempotency Key" are shown in full (for web chat the id contains the visitor session id) | Low | **Fixed** in `4ce2cb7` (same change as A1-02, permission level 1). Needs a deploy and `bench migrate`. |
| A1-04 | Sales Communication Event, Campaign Insight, Research Report, Campaign Member | Open a record as System Admin | App-written history is read-only | Every field is editable and Save is active for System Manager / vendor roles. A record that is an audit trail can be rewritten | Low | Not fixed, by design of the permission table; mention in manual. |
| A1-05 | Event Type, Reply Class, Reply Classification | Open the Message activity list or a record | Plain words | Values show as code words: `dry_run`, `positive_reply`, `call_no_answer`, `received` | Low (wording) | Not fixed (shared DocType JSON). |
| A1-06 | Sales Segment, Sales Capture Form | Open New | Friendly builder | "Rules (JSON)" and "Fields (JSON)" are raw text boxes; a typo gives only "The segment's rules are not valid" / "The form's fields are not valid" with no line number. The friendly builders are in Campaign Studio and Capture Studio | Low | Not fixed; documented. |
| A1-07 | Sales Segment | Save a valid segment | "People now" filled in | Shows 0 and "Counted at" empty until the segment is used or counted elsewhere. There is no Count button on the segment form (the audience form has one) | Low | Not fixed. |
| A1-08 | Sales Capture Form | Type `notacolor` in the accent colour, or `not a url` in "Websites that may show this form", Save | Message about the bad value | Saved without a message; the colour falls back to the default and the invalid website line is dropped silently | Low | Not fixed; documented. |
| A1-09 | Campaign, Member, Event lists on a phone (390 px) | Open the list | All columns readable | The list is wider than the screen; the Status column is cut off and needs sideways scrolling. Filter boxes collapse behind icons | Low | Not fixed (Frappe list layout). |
| A1-10 | Sales Campaign Insight, Sales Campaign Member, Sales Communication Event | Click Add / New | A clear message that the app creates these | Desk offers an empty New form for System Manager. Insights are made by "Analyze with AI" only | Low | Not fixed. |

No JavaScript errors appeared in the console during normal use. The 417 responses seen came only from deliberate invalid saves (they show the message box, as designed).

Light theme re-shoot (20 Dec 2026): all 35 screenshots retaken in the light theme (body background rgb 244,243,251). No new contrast problems seen; the signed-in name and email in the sidebar footer were hidden, and the technical keys stay hidden.

## Not tested
- Start Discovery, Suggest with AI, Write with AI, Check Content, Analyze with AI, Approve and Start, Submit for Approval, Stop Sequence, Send Approved Now, Draft Due Messages: not pressed (spend provider money, use AI keys, or lead to sending). Described from their labels and the form script.
- Publishing a capture form: not done (it would make a public page).
- Market brief and research report creation: they are made by the app; only existing records were opened.

## Records created for this test (please clean up)
- Sales Capture Form `FORM-01619` "MAN-advanced-1 Signup form"; `FORM-01635` "MAN-advanced-1 Website popup"
- Sales Campaign `CAMP-01632` "MAN-advanced-1 Spring outreach" (Draft, two example steps, audience AUD-01622; never submitted)
- Sales Campaign Insight `INS-01633` (sample typed by hand, no AI used)
- Sales Segment `SEG-01621` "MAN-advanced-1 Segment"; `SEG-01634` "MAN-advanced-1 Dhaka textile contacts"
- Sales Audience `AUD-01620` "MAN-advanced-1 Audience"; `AUD-01622` "MAN-advanced-1 Segment audience"
- Sales Targeting Profile "MAN-advanced-1 Targeting"
- Sales Discovery Campaign `DISC-01628` "MAN-advanced-1 Discovery" (status Planned, not started)
- If a second "MAN-advanced-1 Discovery" shows in the list, it came from a test run that was cut off; both are drafts.
