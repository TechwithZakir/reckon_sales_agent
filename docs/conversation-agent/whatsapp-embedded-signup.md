# WhatsApp for every Company: Embedded Signup (overview and owner checklist)

Owner of this page: CA5 (QA and security). Written 2026-12-16 from the code that is in `main` (ES1 `agents/whatsapp_signup.py`,
`providers/whatsapp_signup.py`, the `Sales WhatsApp Connection` DocType; ES2 `conversations/wa_routing.py`) and from the
research in `whatsapp-embedded-signup-research.md`. Sending and templates per Company (ES3) were still being pushed when this was
written; where a sentence depends on them it says so. **Nothing here has been run against Meta.** Every Meta fact is from that
research file; where it says UNVERIFIED, so does this page.

## 1. What this is, in plain words

Reckon is a Meta **Tech Provider**: one Meta app (ours) that many businesses use. A business that uses Conversations
connects **its own** WhatsApp number from the Integrations page by pressing one button and signing in with Facebook. It does
not copy any key or token by hand. After that, its customers' WhatsApp messages arrive in that business's Conversations, its
replies leave from its own number, and its templates are its own.

- The business (the Company) keeps owning its WhatsApp Business Account (WABA) and its number. We only hold the access Meta
  gives us for it.
- **Meta bills the business directly**, on a payment method the business adds to its own WABA. Reckon is not billed and cannot pay
  for it (Tech Provider model).
- The shared Reckon account (**Default WhatsApp - RTL**) is not part of this and is never changed by it.

## 2. How a customer connects (the screens)

1. Integrations, WhatsApp (a Company manager only). The page shows the state (section 3) and, when connecting is possible,
   the button **Connect WhatsApp with Facebook**.
2. A Facebook window opens (Meta's own screens). The customer signs in, picks or creates their WhatsApp Business Account and
   a phone number, and verifies the number by code. Meta calls this Embedded Signup. Closing the window on the last screen counts
   as finishing.
3. Meta gives our page a one-time code (it lives 5 minutes) and the two ids (the WABA id and the phone number id). Our server
   then, in this order: checks the ids, refuses a number another Company holds, exchanges the code for the customer's
   business token, reads the number's name, registers the number with a two-step PIN that **we** make, subscribes our app to the
   WABA, stores the token and PIN encrypted, points the Company's settings at the account, makes the one WhatsApp inbox, and
   writes an audit row.
4. The page shows **Connected**. Customer messages now arrive in Conversations.
5. Last step for the customer, in Meta's WhatsApp Manager (not in our app): **add a payment method to their WABA**. Without it
   they cannot send. Our page should tell them this plainly.

A manager can also press **Check connection** (asks Meta whether the saved token still works) and **Disconnect**.

## 3. The states and the messages the customer sees

| State | When | Message (plain words) | Buttons |
| --- | --- | --- | --- |
| Not connected | no connection record yet | "Not connected. Connect your own WhatsApp number to chat with customers here." | Connect |
| Waiting for Meta approval | the platform switch is **Not live** and this Company has no live connection | "Waiting for Meta approval. WhatsApp connection opens as soon as Meta approves our app. Nothing to do." | none |
| Connected | connection is live | "Connected. Customer messages arrive in Conversations." | Disconnect |
| Expired | Meta no longer accepts the token (code 190), or the stored expiry has passed | "The connection has expired. Connect WhatsApp again; your conversations are kept." | Connect again, Disconnect |
| Disconnected | the manager disconnected | "Disconnected. Your conversations are kept. Connect again whenever you like." | Connect |

Errors during connecting are plain sentences, never Meta's own text (it can hold addresses or tokens): "The sign-in code is
missing. Start the WhatsApp connection again.", "Meta did not return the WhatsApp account and number. Finish the steps in Meta,
then try again.", "This WhatsApp number is already connected to another Company." (it never says which Company), "Meta did not
allow this. Check that the WhatsApp number and account are yours and try again.", "Meta asked us to slow down. Try again in a
few minutes.", "Meta had a problem on its side. Try again in a few minutes.", "The system provider has not set up the Meta app
yet."

Reconnect is the same as connect: pressing it again runs the whole flow, refreshes the token and keeps the same PIN for the same
number (Meta allows only 10 register or deregister calls per number per 72 hours).

## 4. How routing and sending work

**Incoming.** There is one callback URL for the whole Meta app. Every customer's messages come to it. The server finds the
Company from the ids inside the message (`entry[].id` is the WABA id, `metadata.phone_number_id` the number), matched with our
own records of the connection. It never trusts a Company name sent in the request. A message whose account no Company uses, or
that two Companies claim, is **dropped** and logged as an event name plus the last four characters of the id and a short hash:
never the message, a name, a number, a token or a secret. The signature check (`X-Hub-Signature-256`, app secret, raw body) runs
before anything is stored.

**Outgoing.** A reply goes out through the Company's own WhatsApp Account and its own token, never another Company's. Inside the
24 hours after the customer last wrote, free text is allowed; after that only an approved template of that Company's WABA
(Meta error 131047 if free text is tried). Templates are read per WABA. *(ES3, being finished: confirm the exact behaviour
against `conversations/wa_templates.py` and the ES3 notes when they land.)*

**Disconnect.** Unsubscribes our app from the WABA (best effort), deletes our copy of the token and PIN, switches WhatsApp off for
the Company, and keeps every conversation.

## 5. What is stored, and what never leaves

- `Sales WhatsApp Connection`, one row per Company, one row per phone number (a number cannot belong to two Companies).
- The business token and the PIN are encrypted Password fields. They never appear in an API answer, a log line, an audit row or
  an error message. Audit rows hold only the phone number id and the WABA id.
- The app secret and the verify token live in Platform Settings, readable only by the system provider.

## 6. OWNER CHECKLIST (what only the Reckon owner can do in Meta)

Do these in order. Until the last switch (step 10) customers see "Waiting for Meta approval". Everything below is on Meta's side
unless it says otherwise.

1. **Business Verification** of Reckon Technologies Ltd. in Meta Business Settings. It is needed before App Review starts and it
   raises the template limit from 250 to 6,000 per WABA.
   Meta pages: https://developers.facebook.com/docs/development/release/access-verification/
2. **Tech Provider enrolment.** Accept the Tech Provider terms for the business that owns the Meta app. (A Solution Partner is a
   longer process with a credit line; we are not that.)
   https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers
3. **The Meta app** with the WhatsApp use case and the **Facebook Login for Business** product. Add a privacy policy URL, a
   deletion instructions URL (or a data deletion callback) and an app icon.
   https://developers.facebook.com/docs/whatsapp/embedded-signup/overview
4. **App Review** for `whatsapp_business_management` and `whatsapp_business_messaging`, Advanced Access for both. One demo video
   per permission: creating a message template (management) and sending a message that shows up in the WhatsApp client
   (messaging), each with a written description. Ask only for these two; asking for more is a common reason for rejection. Review
   takes about a day and can start before the signup page is finished.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/app-review.md
5. **Facebook Login for Business configuration.** In App Dashboard, Facebook Login for Business, Configurations: use Meta's template
   "WhatsApp Embedded Signup Configuration With 60 Expiration Token" or a custom one (login variation "WhatsApp Embedded
   Signup"). Copy the **configuration ID** into Platform Settings, field "WhatsApp Embedded Signup configuration ID". Also put the
   **App ID** in "Meta app id".
   https://developers.facebook.com/docs/whatsapp/embedded-signup/implementation
6. **Allowed domains and redirect.** App Dashboard, Facebook Login for Business, Settings, Client OAuth settings: add the HTTPS
   domain that serves the Integrations page (and any dev domain) to **Allowed domains** and **Valid OAuth redirect URIs**; set
   "Use Strict Mode for redirect URIs" to Yes. Without this the signup window returns nothing.
7. **App secret and verify token.** Put the **app secret** and a long random **verify token** in Platform Settings ("Meta app
   secret", "Meta verify token"). Never paste them in chat, email or a ticket.
8. **Webhook.** In App Dashboard, Webhooks, product "WhatsApp Business Account": callback URL
   `https://<production host>/api/method/frappe_whatsapp.utils.webhook.webhook`, the same verify token, then subscribe the fields
   `messages`, `message_template_status_update`, `message_template_quality_update`, `phone_number_quality_update`,
   `account_update`, `account_alerts`. One URL serves all Companies; do not use per-customer override URLs.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint
9. **Test before going live.** In development mode only people with the admin, developer or tester role on the app can run the
   signup. Add the testers, connect one test number end to end, and send and receive one message. Use a number that is not the
   shared Reckon number.
10. **Go live.** When Meta approves the review, set Platform Settings, "Meta app status for WhatsApp signup", to **Live**. Until
    then keep it **Not live** (customers see "Waiting for Meta approval"). Leave it **Unknown** only if you want nothing assumed.
11. **Billing, told to customers.** Each customer adds a payment method to their own WABA in WhatsApp Manager and Meta bills them
    directly, in one of Meta's billing currencies (BDT is not on the list; likely USD). Messages are priced per delivered message by
    category and country. See Meta's pricing page before quoting a rate.
    https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing.md

Limits worth knowing: 10 new WhatsApp accounts per rolling 7 days until Access Verification and App Review are done, then 200.
Messaging limits (people messaged outside a service window per 24 hours) start at 250 per business portfolio. The Graph version is
a setting; the code defaults to v23.0, which Meta supports until 2027-10-08, so plan to move it.

## 7. Owner questions (open; from the research file, plus two from the code)

1. Is the Meta app (name and App ID) created, and which business portfolio owns it? **Is Reckon already a Tech Provider and
   Business Verified?** (The shared app ReckonCoPilot: is it that one?)
2. Has the owner accepted the Tech Provider terms and started App Review? Which of `whatsapp_business_management` and
   `whatsapp_business_messaging` have Advanced Access?
3. Has Access Verification been completed (it raises onboarding from 10 to 200 new accounts per 7 days)?
4. Can the owner create the Facebook Login for Business configuration and give us the configuration ID; which token expiry option?
5. Which production domain hosts the Integrations page (HTTPS, in Allowed domains and Valid OAuth redirect URIs)? Which callback
   URL, verify token and app secret handling for the single webhook?
6. Which Graph API version (v25.0 or v26.0) after a sandbox test, given v23.0 expires 2027-10-08?
7. Privacy policy URL, deletion instructions URL, app icon for App Review; who records the demo videos?
8. **How do customers pay?** Directly to Meta with their own card (Tech Provider model)? Do Bangladeshi customers' cards work, in
   which currency? Does the owner want to become a Tech Partner or Solution Partner for a credit line?
9. Will customers use new numbers, existing WhatsApp Business app numbers (a different flow, not supported until read in detail),
   or numbers from another provider (needs migration)?
10. Does the owner have a test WABA and test number, and which people are added to the app as testers?
11. Code question: the signup page and API return the Graph version `v23.0`; should it read the platform setting instead?
12. Deauthorize and data-deletion callbacks are not implemented; Meta requires one deletion URL or callback in App Settings. Which?

## 8. What QA covers (and does not)

`tests/test_es_security.py` (fakes only, no Meta, no send) checks: Company A and B isolation for webhook routing, tokens, sending and
templates; unknown ids dropped without a body in the log; the signature check; that no token or PIN reaches a log, an API answer,
an audit row or an error; that a number held by another Company is refused without naming it; that connect, disconnect and
reconnect are for managers only and that the Company never comes from the request; and that the shared Default WhatsApp - RTL
account is unchanged. It does **not** prove Meta's behaviour, real encryption at rest, database unique indexes, or the real
webhook path: those need the sandbox acceptance run (`docs/conversation-agent/acceptance-checklist.md`).

## Who may choose the WhatsApp account

A Company connects its own number with **Connect WhatsApp with Facebook**. Picking an account by hand, the webhook address
and the manual token steps are shown to the system provider only, and the server refuses a Company that tries to set an
account it did not connect itself (`may_use_account`). An account nobody holds yet may be the platform's own or one another
Company released.

## Several numbers in one Company

- A Company may have up to 5 numbers. **Connect** adds a number; it never replaces the one already there.
- The **main number** (`Sales Agent Settings.whatsapp_account`) is used by campaigns and new outgoing chats. Disconnecting it
  promotes another connected number of the Company.
- Each added number gets its own inbox (`WhatsApp +…`), created with the assistant **off**. A reply, and its templates, always
  use the number the customer wrote to; a disconnected extra number is refused, never answered from the main one.
- Code: `conversations/wa_numbers.py`. No schema change and no migration: the extra numbers are the existing
  `Sales WhatsApp Connection` rows.
- Not built: choosing which number a campaign sends from.
