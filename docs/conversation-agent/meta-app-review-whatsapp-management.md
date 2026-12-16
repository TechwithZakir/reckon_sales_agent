# Meta App Review: `whatsapp_business_management` (ReckonCoPilot app)

Owner: Reckon Technologies Ltd. Prepared by the lead for the owner to submit. **Do not submit until the connect flow is deployed and the
screen recording below exists.** The submission also renews every permission the app already holds, so it must be accurate.

## Before you submit (all must be true)
1. The connect flow is deployed on a site Meta's reviewers can open (the production site `app.reckon.tech`), with a login they can use
   (see "Reviewer access" below). Meta reviews the live app, not a mock-up.
2. The app is in Live mode (confirmed 16 Dec 2026) with a privacy policy URL, terms URL and app icon set (Settings > Basic).
3. Business Verification is done (confirmed: Reckon Technologies Bangladesh, verified since 22 Nov 2024).
4. Tech Provider enrolment is confirmed (not yet seen): WhatsApp > Partner Solutions in the app dashboard.
5. The webhook callback `https://app.reckon.tech/api/method/frappe_whatsapp.utils.webhook.webhook` has the `messages` field subscribed
   (confirmed) and the Meta app secret is saved in Platform Settings.

## How to submit
Developers dashboard > ReckonCoPilot > App Review > Permissions and Features > `whatsapp_business_management` > Request advanced access
(a draft with only this new request already exists under App Review > Requests). Fill in the usage text and attach the recording, then press
Submit yourself. Submitting also asks Meta to re-check the permissions already granted; they are all in use (see "Existing permissions").

## Usage text (paste into "Tell us how you use this permission")
Reckon Sales Agent is a business software service (a Frappe application) for small and mid-size companies. It includes a shared inbox where
a company's staff answer customers on several channels, including WhatsApp.

We use `whatsapp_business_management` so that each business customer can connect its own WhatsApp Business Account to its own workspace
using WhatsApp Embedded Signup, and so that we can manage that account on the business's behalf:
- read the connected business's WhatsApp Business Account and phone number details, to show the business which number is connected;
- register the phone number the business chose in Embedded Signup;
- subscribe our app to that account's webhooks, so incoming customer messages and delivery receipts reach the business's own inbox;
- read the business's own message templates and their approval status, so staff can pick an approved template when the 24-hour customer
  service window is closed.

We never act on a business's WhatsApp Business Account unless a person from that business connected it themselves through Embedded Signup.
Each business can disconnect at any time from the same screen; disconnecting removes our stored access token and stops the webhook
subscription we created. We do not read or manage accounts that were not connected this way, and we do not share one business's data with
another business. Access tokens are stored encrypted per business and are never shown or logged. The business, not Reckon, owns its
number, its templates and its Meta billing.

## Reviewer access (give Meta a way in)
Create a dedicated reviewer user on the production site with the Sales Agent manager role in a dedicated demo Company (no real customer data),
and put its sign-in details in Meta's "Testing instructions" box. Do not use your own account. The owner creates this user and sets its
password; nothing in this repo contains it. Remove the user after the review.

Testing instructions text:
1. Sign in at https://app.reckon.tech with the reviewer account supplied in the submission form.
2. Open Sales Agent > Conversations > Settings, then the "WhatsApp" card.
3. Press "Connect WhatsApp". The WhatsApp Embedded Signup window opens. Sign in with the test Facebook account supplied, choose or create
   a WhatsApp Business Account and a phone number, and finish.
4. Back on the card, the status shows "Connected" with the number. Send a WhatsApp message to that number: it appears in the Conversations
   inbox under the WhatsApp inbox.
5. Reply from the inbox; the delivery state (sent, delivered, read) shows in the conversation.
6. Press "Disconnect" on the card: the status changes to "Disconnected" and sending stops.

## Screen recording script (about 3 minutes, no real customer data, no real tokens on screen)
Record the whole screen at 1080p with the browser address bar visible. Narrate or add captions in English.
1. 0:00 Show the app at `app.reckon.tech`, signed in as the reviewer. Say what the product is.
2. 0:20 Conversations > Settings > WhatsApp card showing "Not connected".
3. 0:35 Press "Connect WhatsApp"; show the Embedded Signup window in full, every step: Facebook login, business choice, WhatsApp Business
   Account and number, verification, permissions screen naming the app and the access requested.
4. 1:30 The card shows "Connected" with the verified name and number.
5. 1:45 From a phone, send a WhatsApp message to the number; show it arriving in the Conversations inbox.
6. 2:10 Reply from the inbox; show the message on the phone and the delivery state in the thread.
7. 2:30 Open the template picker (shown when the 24-hour window is closed) to show approved templates are read.
8. 2:45 Press "Disconnect"; show the "Disconnected" state and that sending is blocked.

Use a Meta test number or the owner's own number only. Do not show the app secret, an access token, or the reviewer's password. Blur the
phone number of any real person who is not the owner.

## Existing permissions that the same submission renews
`whatsapp_business_messaging`, `pages_read_user_content`, `Human Agent`, `pages_manage_posts`, `pages_show_list`, `pages_manage_metadata`,
`pages_user_locale`, `pages_user_gender`, `pages_manage_engagement`, `instagram_manage_comments`, `pages_messaging`,
`Business Asset User Profile Access`, `instagram_content_publish`, `business_management`, `instagram_manage_messages`, `read_insights`,
`pages_read_engagement`, `public_profile`, `pages_user_timezone`, `instagram_basic`, `email`. Meta may ask for a fresh explanation of each.
Check that every one is still used by the app; remove the ones that are not, rather than renewing them.

## Open points for the owner
- Tech Provider enrolment status (not confirmed).
- Whether the privacy policy page names WhatsApp data handling and the Bangladesh Data Protection position; reviewers read it.
- Who will be the reviewer test Facebook account, and its phone verification, if the Embedded Signup window needs one.
- Meta may ask for a data-use questionnaire (Data Protection Assessment) on this submission.
