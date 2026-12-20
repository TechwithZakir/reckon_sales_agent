# Bugs found: chapter connect-and-settings

Site: sandbox `https://erpdev.reckon.tech`, signed in as System Admin, company "Reckon Technologies Ltd.". Nothing was saved, connected, created or deleted.
Browser console: no errors on any of the seven pages, except one 404 caused by the unknown-prospect check (CS-008).

| ID | Page | Steps | Expected | Actual | Severity | Status |
|---|---|---|---|---|---|---|
| CS-001 | Integrations panels, Sales Agent Settings form | Open Integrations, card **Twilio** (or open the Settings form for the company). Look at **Messaging Service SID**; in Settings also **AI model**, **ARI user**, **Caller ID**. | Empty boxes unless a person typed a value. | Five plain text settings hold the user name `Administrator`: `ai_model_override`, `twilio_messaging_service_sid`, `ari_username`, `sip_caller_id` (and `autopilot_consent_by`, which is legitimate). They are not defaults in the record type. Most likely a browser's saved sign-in filled the box next to a secret-key box and **Save** stored it; a wrong AI model or SID would break the feature. | High | **Fixed for the Integrations panels** (autofill off on plain boxes, test `tests/test_man_connect_settings.py`, commit 955c6f0). Not changed: the Desk form fields (shared record type JSON, lead-owned) and the **existing wrong values**: the owner should clear those four fields in Settings. Autofill itself could not be reproduced in a headless browser, so confirm in the real browser. |
| CS-002 | Integrations | Look at the card **AI model** and the **Limits and capacity** box. | Same story in both. | Card says **Connected**, status **On**, while Limits and capacity shows red "AI is paused. The AI key is not valid. Ask your administrator to update it." (appeared during testing, with 37 then 38 AI calls). | Medium | Not fixed (status logic in `api_channels.py` and the platform AI key; the cause may be another test run). |
| CS-003 | Costs and Usage | Press **Change the limit**. | Land where the limit can be changed. | Opens Media Studio on its first tab (**Make something**); the budget is on **Your brand**. No way to pre-select a tab. | Low | Not fixed (needs a tab option in `media_studio.js`, another chapter's page). |
| CS-004 | Integrations, Shopify, WooCommerce, BigCommerce panels | Open the panel; read **Last synced**. | Date in the site's format (dd-mm-yyyy hh:mm). | Raw `2026-12-14 17:10:02.046840` (also `Synced 2026-12-14 16:01` on the cards). | Low | Not fixed (the text is built on the server). |
| CS-005 | Chrome extension | Read "How to install and connect" and the privacy line. | Plain words. | Says "The installation steps are in extension/README.md" and "Read the privacy statement at /lead-capture-privacy" (file name and raw address). | Low | Not fixed: changing the sentences needs new Bangla rows in `translations/bn.csv` (lead-owned; the test `test_every_label_has_a_bangla_row` enforces it). |
| CS-006 | Data protection | Look at **Erasure log**, column **When**. | Date in the site's format. | Raw `2026-12-17 14:58:40.961031`. | Low | **Fixed** (date formatted). |
| CS-007 | Data protection | Press **Check** with an empty **Prospect ID**. | A message. | Nothing happened. | Low | **Fixed** ("Enter the prospect ID."). |
| CS-008 | Data protection | Type `MAN-connect-none`, press **Check**. | A friendly "No such prospect" sentence. | Dialog "Not found: Sales Prospect MAN-connect-none not found / The resource you are looking for is not available" and a 404 in the console. | Low | Not fixed (server answer in `api_v1_dataprotection.py`; wording needs Bangla rows). |
| CS-009 | Agent Runs | Open a run, press **← All runs**. | Address unchanged. | Address got a `#` added. | Low | **Fixed**. |
| CS-010 | Health check | Read the yellow line "23 background jobs have failed. Open the failed jobs and the Error Log." | Something a business user can act on. | Technical words ("Error Log") and no link or button. Also the money card shows `$0.00` while Costs and Usage shows `USD 0.00`; "Last check: unknown" is English-only, raw word. | Low | Not fixed (message comes from the server; wording needs Bangla rows). |
| CS-011 | Integrations | Compare counters with cards. | Counters count integrations. | The three counters and the status chips count all 46 cards, including 19 system provider setting cards that show On/Off, not Connected/Not connected. | Low | Not fixed. |
| CS-012 | Integrations, panel **Facebook & Messenger** | Open the panel. | One clear message. | The checklist line "Your system provider set up the Meta app" is shown together with the red sentence "Your system provider has not set up this app yet." (the **Meta app** card says "Needs the secret"). | Low | Not fixed (needs the owner's decision on the wording). |
| CS-013 | Data protection | Look at the page at full width. | Same margin as other pages. | Content touches the left edge of the card with no padding. The tags `{offer}` and `{optout}` in the notice are not explained. | Low | Not fixed. |
| CS-014 | Chrome extension | Look at the connections table at 1440 px. | One-line **Switch off** button and status. | **Switch off** and the status badge wrap over two lines. | Low | Not fixed. |

## Observations (not bugs)

- The Settings menu entry opens a list of 16 company records, not a form; a normal customer sees only their own row.
- The Agent Runs detail shows one line per step with no time, cost or starter, for these test runs.
- Provider cards **Test** buttons and all **Save** buttons were not pressed (see the chapter, "What was not tested").
- Four connections "QA…" on the Chrome extension page and "zz test" lines in the Data protection erasure log are earlier QA data, not created here.

## Records created by this chapter (prefix MAN-connect-and-settings)

None. No record was created, changed or deleted.
