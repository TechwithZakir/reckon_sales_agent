# Owner steps: connect the extension and test the API key (erpdev)

Written 2026-12-15. For the owner. Nothing here is done by a session: you create the keys and paste them yourself.

## Why the extension failed before
Frappe v16 answers `401 AuthenticationError` to any two-part `Authorization` header it does not recognise (a Bearer token or a
`token` pair), **before our code runs**. The extension used `Authorization: Bearer rsl_...`, so every call was refused and the
popup went back to the connect form. Fixed in `6c170a3`: the extension sends `X-Reckon-Token` instead (extension 0.1.1 and
later; current is 0.1.4). The Conversation Agent's API channel had the same problem and now reads `X-Reckon-Key` (`c3d2daf`).

## A. Connect the Chrome extension (an `rsl_` connection)
1. Load the extension: unzip `save-to-reckon-extension-0.1.4.zip`, open `chrome://extensions`, switch on **Developer mode**,
   press **Load unpacked**, choose the unzipped folder. The card must say version 0.1.4.
2. On the site open **Sales Agent, Connect and settings, Chrome extension** (`/desk/sales-agent/lead-capture-tokens`).
3. Tick **Allow the Chrome extension for this company**. (Read the yellow legal notice first.)
4. Type a name for this computer (for example "Owner laptop") and press **Create connection**.
5. Press **Copy the code**. It is shown once; it starts with `rsl_`. Also copy the address (for example `https://erpdev.reckon.tech`).
6. Click the extension icon, paste the **site address** and the **token**, press **Connect**, and press **Allow** when Chrome
   asks for access to that site. The popup should show "Saving to ...".
7. Open a business's own web page (not your Reckon site) and press **Save**. It appears in **Review new leads** as Pending.
To stop it: **Switch off** the connection on the same page, or **Switch off all my connections**.

## B. Make a customer-message API key (an `rsk_` key) on an inbox
Only the owner does this. A key can post customer messages into the company's inbox.
1. Open the Conversations area, then **Inboxes and channels**.
2. **Add channel**, choose **API**, give it a name, and fill in the https address replies should be sent to.
3. Press **Make a key**. The key (`rsk_...`) is shown once. Copy it into your own secret store. Never paste it into chat.
The app then posts to `/api/method/reckon_sales_agent.api_v1_conversations_public.api_channel_post` with the header
`X-Reckon-Key: rsk_...` and a JSON body `{external_id, sender: {id, name, email, phone}, text}`.

## C. Chrome test script (run after A and B are done by the owner)
Run in Chrome, signed in on erpdev, with the owner's own tokens. A session never creates or pastes the key.
1. Extension: from a business page press **Save**. Expect "Saved" and a new Pending row in Review new leads.
2. Press **Save** again on the same page. Expect the duplicate warning (the same business is not saved twice).
3. Open the Chrome extension page and check the connection's **Last used** moves and the use counts under "Use today".
4. On the Google Maps page of a business: expect the Places message until a Places key is set in Sales Agent settings,
   then expect up to 3 candidates to pick from.
5. **Switch off** the connection and press Save again: expect the popup to go back to the connect form.
6. API key: post one test message with `X-Reckon-Key` (from the owner's own terminal). Expect `200` and a new conversation in
   the inbox. The same call with a wrong key must give `401 "The API key is not valid."`.
7. Reject any test prospects you created afterwards (Review new leads, tick, **Reject**).

## Cautions
* One `bench migrate` at a time on the shared bench; check nobody else is running one first.
* A backup before any deploy. Production deploys are the owner's call.
