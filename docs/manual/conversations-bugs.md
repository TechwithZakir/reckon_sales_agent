# Conversations chapter: bugs and notes (UI test of 2026-12-20)

Site: sandbox `erpdev.reckon.tech`, Administrator, English. Pages: Help Center, Help Article, Support assistant, Chat and
channels, Conversation settings, Conversation reports, and the visitor website chat page. Tested at 1440 px and 390 px.
Console: no errors and no failed requests on any page or dialog (the visitor page logs one 404 for a resource, see CV-024).

An earlier tester already listed many problems in `docs/release/ui-bug-list-conversations-2026-12-17.md` (CV-001 to CV-018).
Most of those are fixed now (History works, tabs are styled, empty-field messages are inline, the date-order message
exists). The ones I still saw keep their old id. New ones start at CV-019.

| ID | Page | Steps | Expected | Actual | Severity | Status |
|---|---|---|---|---|---|---|
| CV-010 (still) | Conversation reports | Look at the From and To boxes at 1440 px | From and To beside the range buttons, boxes of normal width | "From" sits alone after the range buttons and both date boxes stretch the full width of the card, stacked (`.cvs input[type=date]` is `width:100%`; `.cvs-range` has no rule). Same on a phone, where it reads acceptably. | low | Not fixed: a CSS change in `conv.css` needs the `?v=` bump across 12 files and the hash map (`scripts/conv_asset_versions.py`), which is a release step. |
| CV-014 (still) | Visitor chat `/chat/<wrong key>` | Open `/chat/notarealkey123` | The plain "This page does not exist" page used by `/help`, `/f`, `/l` | Raw "Server Error – 404: There was an error building this page". | low | Not fixed: `www/chat/index.py`, `frame.py` and `rate/index.py` are guarded by the asset-version check and a test (`test_conv_plain404.py`) that lists them as still raising on purpose. Needs the same release step. |
| CV-015 (still) | All five pages | Look at the bottom-left | Nothing over the content | The blue "Conversations N" bubble floats over the last lines of content (visible in the Its answers, Quick reply and Data screens) and over the Ask AI buttons on a phone. | low | Not fixed (`conv.css`, release step). |
| CV-011 (partly) | Help Center, New article | Open Add an article at 1440 px | Editor and Preview inside the card | The Preview box and the "Import from a web page or text" button touch the right edge of the card; the card itself is clipped at the right edge on this page and on Support assistant. No sideways scroll. | low | Not fixed. |
| CV-019 | Help Center, new article | Add an article, type a title, click Save draft | After saving, the screen shows the saved article (title, status, Send for review, Delete, History) | A green "Saved" appears, but the heading stays "New article", the address stays `/article/new` and Send for review / Delete / History are missing until the article is reopened from the list. A second Save draft updates the same article (no duplicate was created in the list). | low | Not fixed: `help_article_editor.js` is in the version-hash map; the Publish path also calls the same save, so it needs care. |
| CV-020 | Support assistant, Its answers | Open the tab | Plain words | The outcome line shows internal codes: `no_knowledge`, `data_failed`, `draft_for_approval; data:shop_orders:ok`. Breaks the plain-language rule. | medium | Not fixed (needs a code-to-words map and translations in `bn.csv`, a lead-owned file). |
| CV-021 | Conversation settings: WhatsApp vs Chat and channels | Open Conversation settings → WhatsApp, then Chat and channels | The same state | Settings says "Not connected", while Chat and channels, Inboxes, and the Inbox list a WhatsApp inbox that is **On** and Send a test says the connection looks fine. | low | Not fixed. Needs a look: the inbox may be a leftover from an earlier connection. |
| CV-022 | Conversation settings, inbox edit | Edit an inbox at 1440 px | All seven tabs visible | The tab row is cut off ("AI assist…", "Files" hidden); you must scroll the row sideways, with no hint that it scrolls. | low | Not fixed. |
| CV-023 | Support assistant, What it knows | Open the page with one source | "Your source is up to date." | "All 1 sources are up to date." (grammar). | low | Not fixed: a new sentence needs a Bangla translation in `bn.csv` (lead-owned). |
| CV-024 | Visitor chat `/chat/<key>` | Open the page signed out | No failed requests | The browser console shows one "Failed to load resource: 404" (a file or request the page asks for does not exist). The chat itself works. | low | Not fixed; not traced. |
| CV-025 | Support assistant, Add a source | Click Add with the default choice | A message if the choice is incomplete | The dialog closed and a "Help center articles" source was added straight away (language left empty). That is allowed, but it happened with one click on the default, so people can add a source by accident. | info | Not a defect; recorded because it changed the sandbox (see records below). |
| CV-026 | Help Article (Desk form) | Open any article in the Desk form | Only the fields a person should change | Shows technical fields (Slug, Body html, Version, Translation group, Plain text, Position) and an editable Status, so Status can be set to Published without the Publish action. Not tested whether that is blocked on save. | low | Not fixed, not tested. |
| CV-027 | Chat and channels | Look at the website chat settings | Plain choice names | The **Colour** list shows lower-case English names ("blue") and the topic dialog's **Language** shows raw codes ("en"). | low | Not fixed. |
| CV-028 | Conversation settings, Quick replies | Enter `bad word!` as the short word | Message uses the field's label | The field is called "Short word", the message says "The short code can use lowercase letters…". | low | Not fixed. |
| CV-029 | Help Article list (Desk) | Open `/desk/help-article` and look at the left menu | The page you are on | Opening the Help Article list (`/help-article`) highlights **Home** in the left menu, not Help Center. | low | Not fixed. |
| CV-030 | Support assistant, Customer records (light theme) | Open the tab while every lookup is off | Readable text | The dimmed parts of each lookup card ("Details the customer may be shown", the tick boxes, "Send answers without approval" and its note) are very pale grey on white and hard to read in the light theme. They are switched off on purpose, but the text should stay readable. | low | Not fixed (CSS change needs the `?v=` bump and hash map). |

## Still true from the earlier list (not re-tested)
CV-003, CV-004, CV-005, CV-006, CV-012, CV-013, CV-016, CV-017, CV-018: I did not repeat the double-click and
invalid-number tests because they create duplicate records. CV-016 (unknown settings section address) I did not retest.

## Not tested, and why
- **Try it** (a real question): can use one of the month's AI answers.
- **Publish**, **Send for review**, **Delete** an article, **Open to the public**, **Make private**, **Import** (reads an
  outside page): publish, delete or read outside content.
- **Add a channel** (saved), **Save** on website chat settings, **Make a new key**, **Remove this channel**, **Connect
  WhatsApp**: change channel connections (not allowed in this run).
- **Support assistant** Save buttons, **Replies by itself**, test mode, Refresh / Pause / Remove, **Good answer / Not good**,
  Customer records switches: shared settings or feedback records.
- **Download as a spreadsheet**: downloads a file.
- **Data and privacy Save**, **My alerts Save**: shared setting / the owner's own preferences.
- **Save** of Macros, Rules, Working hours, Answer time, Details about people, Customer rating: opened and cancelled only.
- The public help center `/help/...` (not public on the sandbox), Email / API / Telegram / Messenger / Instagram channel
  settings (those channels are not set up), sending a message in the visitor chat, a non-manager role view.

## Test records I created on the sandbox (please clean up; I deleted nothing)
- Help Article `MAN-conversations test article` (Draft, id `84kfe6d853`).
- Conversation team `MAN-conversations team`.
- Conversation label `MAN-conversations label` (Blue).
- Quick reply `MAN-conversations reply` (short word `man-conv`).
- Support assistant knowledge source "Help center articles" (kind Help articles, 0 passages) added by one click of Add in
  the Add a source dialog (not named MAN- because the name is chosen by the app). It can be removed with **Remove** on
  Support assistant → What it knows.
- A visitor chat session may have been created when I opened `/chat/<key>` signed out (no message was sent).
- Added later for the screenshots (via the normal screens, nothing sent, all fake):
  - Conversation detail `MAN-conversations customer number` (key `man_customer_no`, a person, text).
  - Answer time `MAN-conversations answer promise` (first answer in 30 min, finish in 480 min).
  - Working hours `MAN-conversations office hours` (Asia/Dhaka, Monday to Friday 09:00 to 17:00).
  - Macro `MAN-conversations billing macro` (one step: add the `MAN-conversations label` label).
  - Automatic rule `MAN-conversations refund rule` (kept **off**; when a message contains "refund", add the label).
  - Help center topic `MAN-conversations Delivery` (fake description).
- Not filled with sample data: Conversations, Held messages and Conversation reports need real or visitor messages, which I
  was told not to send, so those pages still show no data.
