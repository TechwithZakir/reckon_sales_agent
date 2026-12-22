# Chapter: Campaigns

This chapter covers the six places where you plan, write and watch outbound messages:

1. [Campaigns](#1-campaigns-campaign-studio) (Campaign Studio)
2. [Signup forms and lists](#2-signup-forms-and-lists-capture-studio) (Capture Studio)
3. [Automations](#3-automations-automation-studio) (Automation Studio)
4. [Message templates](#4-message-templates-sales-templates)
5. [Messages sent](#5-messages-sent-sales-outreach-message) (record type Sales Outreach Message)
6. [Do-not-contact list](#6-do-not-contact-list-sales-suppression-entry) (record type Sales Suppression Entry)

## What this chapter is about

Campaigns are how you keep in touch with many people at once without losing the personal touch. You collect contacts and keep the list clean, write messages once as templates, send them as a campaign or as an automatic series, and watch who responds. A do-not-contact list keeps you from messaging anyone who asked you to stop, and every message is recorded so you can check it later. Each section below starts with what the screen is for and when you would use it.

**Read this first: nothing here sends anything by itself.** A campaign is approved by a person before it starts. On the test
site (erpdev) sending is switched off, so campaigns run as tests and reach nobody; the Campaigns overview says so in a banner.
The screenshots come from that test site with test data, in the light theme. Bugs found while testing are listed in
[campaigns-bugs.md](campaigns-bugs.md).

All six pages are in the left menu under **Campaign**: *Campaigns*, *Signup forms and lists*, *Automations*, *Message templates*,
*Messages sent*, *Do-not-contact list*. The first four also link to each other from the buttons at the top of the page.
Each studio page has a **Help** button (top right) that opens a short guide with the words you will meet (Lead, Audience, Segment,
Template, Automation, Autopilot, Pilot, Opt-out, Double opt-in, Bounce) and a link to replay the welcome tour.

---

## 1. Campaigns (Campaign Studio)

**What this is for.** A campaign is how you reach a whole group of people with a planned message, instead of writing to each one by hand. This screen is where you plan it, get it approved and then see who opened, clicked or replied.

**When you would use it.**
- A sales rep wants to tell 200 past customers about a spring offer and see which of them answer.
- A manager wants to approve a rep's draft before anything goes out, and check how earlier campaigns performed.
- A marketer wants to send a short series of follow-up messages over two weeks to people who showed interest.

**What it is for.** Send one message, or a series of messages, to a group of people and see what they do with it: opened,
clicked, replied, bounced, opted out. **Who uses it.** Sales users make drafts; a manager approves and starts campaigns and
changes autopilot.

**How to open it.** Left menu → Campaign → **Campaigns**. Address: `/desk/sales-agent/campaign-studio`.

### Screen tour

![Campaigns overview](images/campaigns/01-campaign-studio.png)

Top bar buttons: **Message Templates**, **Signup forms and lists**, **Automation Studio** and **Agent Studio** jump to those
pages. **Help** opens the guide. Under the bar there are five tabs.

**Overview**
1. Tiles: **Active campaigns** (with how many are waiting for approval), **Sent, last 30 days**, **Opened**, **Clicked**,
   **Replied**, **Opted out** (each shows a percentage and "x of y").
2. A banner (shown only when sending is off): "Sending is switched off, so campaigns run as tests and reach nobody."
   If message drafts wait for approval you also see a note with a link **Open Agent Studio**.
3. **Funnel, last 30 days**: Sent, Delivered, Opened, Clicked, Replied as bars. Opens are approximate, because some mail apps load
   images in advance.
4. **Activity by day**: small bars per day (blue sent, green opened). "No activity yet." when nothing was sent.
5. **Copilot suggests**: tips such as "4 approved prospects are not in any campaign", each with a button (here **New audience**).
6. **Autopilot: Off** and the button **Change autopilot settings** (opens the last tab).

**Campaigns**

![Campaigns tab](images/campaigns/07-campaigns-tab.png)

A search box, a page-size picker (5 to 100 per page) and a table with **Campaign**, **Sent**, **Opened**, **Clicked**, **Replied**,
**Bounced**, **People**. Click a heading to sort. Each row shows the name, a status badge (Draft, Pending Approval, Active, Paused…),
the channel and the audience. **New campaign** (top right) starts the wizard. If you left a wizard half done, a note
"You have an unfinished campaign" with **Continue** appears.

**Audiences**

![Audiences tab](images/campaigns/08-audiences-tab.png)

An audience is the group of people a campaign goes to. The tab lists each audience with its type, how many people it holds
("1 people · 0 with email · 1 with phone · 1 campaigns · counted yesterday") and four buttons: **Start a campaign** (opens the
wizard with this audience chosen), **Edit**, **Count again** (recount who matches now) and **Delete**. **Start from:** shortcuts
make a new audience from *Lead Finder leads*, *CRM leads*, *Customers* or *CRM contacts*.

**Recipients**

![Recipients tab](images/campaigns/09-recipients-tab.png)

Everything each person was sent and what they did, across all campaigns: **Person**, **Warmth**, **Score**, **Opened**, **Clicked**,
**Replied**, **Campaigns**. It says "Nobody found." until something has been sent (empty on the test site).

**Copilot & Autopilot**

![Copilot and Autopilot](images/campaigns/10-autopilot-tab.png)

- **Autopilot**: choose how much the agent may do alone. **Off**: a person approves every message. **Assist**: the copilot suggests
  and creates internal follow-up tasks for people who engage; a person still approves every message. **Auto-send**: after a person
  approves a campaign its messages go out on their own, inside the sending window and daily limits. Autopilot never overrides consent,
  opt-outs, daily limits, the sending switch or the kill switch.
- **Sending window**: for example `09:00-20:00` (server time). Messages wait outside it. Empty means any time. Press **Save**.
- **Tracking**: **Track email opens** and **Track link clicks (email, SMS, WhatsApp)**.
- **Copilot suggests**: the same tips as on the overview, with action buttons.

These settings are shared by everyone in the company; they were only read during testing (not changed).

### Task A: start a campaign with the wizard
Campaigns tab → **New campaign**. The wizard has four steps shown as 1 Setup, 2 Audience, 3 Content, 4 Schedule & review.

1. **Setup**

   ![Wizard step 1](images/campaigns/11-wizard-1-setup.png)

   Pick a starting point (**Make an announcement**, **Follow up a new lead**, **Re-engage quiet people**, **Invite to an event**,
   **Offer customers more**; each fills in the goal and the number of steps), then fill **Name** (required), **Goal**
   (Book a meeting, Re-engage, Upsell, Event invite), **Language** (English or Bangla) and **Offer or next step**.
   Pressing **Next** with no name shows "Give the campaign a name." under the field:

   ![Name required](images/campaigns/12-wizard-1-validation.png)

2. **Audience**: "Who should receive it?" Tick one audience (each shows people, with email, with phone, and a **Permission recorded**
   badge when SMS or WhatsApp permission was recorded) or press **New audience**. Going on without a choice gives
   "Choose who should receive it."

   ![Wizard step 2](images/campaigns/14-wizard-2-audience.png)

3. **Content**: "What will you send?" Each step is an **approved** template (Email, SMS, WhatsApp or LinkedIn). For each step choose a
   template and set **Starts** (first step) or **Wait (days after the previous step)**. **Remove** drops a step, **Add a step** adds one,
   **Build a new template** opens the template builder, and **Open in the builder** edits the chosen template. Under the steps a
   note says who each step can reach (for example "Email reaches x of y people"). A step with no template gives
   "Choose a template for every step."

   ![Wizard step 3](images/campaigns/16-wizard-3-content.png)

4. **Schedule & review**: **Start date**, **Most messages per day** (default 50), and the box **Start with a pilot** (only the first
   people, and some held back to measure the effect; then **Pilot size** and **Held back, percent** appear). A summary lists the
   steps, says whether sending is on, shows the autopilot level and ends with "Creating it does not send anything."

   ![Wizard step 4](images/campaigns/19-wizard-4-review.png)

   Choose **Create draft** (save it, nothing else) or **Create and submit for approval**. **Back** goes one step back and
   **Start over** clears the wizard. **All campaigns** leaves it; the wizard keeps an unfinished campaign so you can **Continue** later.

**What happens next.** You land on the campaign page with a green message "Draft created. Submit it for approval when you are ready."
(In the test only **Create draft** was used.)

### Task B: read one campaign

![Campaign page](images/campaigns/20-campaign-detail.png)

Click a campaign in the list. The page shows the name and status, then tiles (People, Sent, Opened, Clicked, Replied, Bounced,
Opted out, Deals), a verdict ("Too early to judge: 0 sent so far" until 30 messages have gone out), where people drop out, the
funnel, activity by day, Copilot tips, results **By channel**, the **Steps**, **Most clicked links** and **Most engaged people**
(click a person to open the lead). If subject lines are being A/B tested, a card compares them.

Buttons on the top right depend on the status:

| Button | Shown when | What it does |
|---|---|---|
| **Submit for approval** | Draft or Paused | Sends it to a manager (not pressed in testing) |
| **Approve and start** | Pending Approval, manager only | Approves and starts it; asks again if the content check found issues (not pressed) |
| **Write drafts now**, **Add new people**, **Pause** | Active | Writes message drafts now, adds people who joined the audience, pauses (not pressed) |
| **Check content** | always | Runs the content check and shows the result in a window |
| **Export CSV** | always | Downloads the campaign's people (not pressed) |
| **Open the form** | always | Opens the full record |

![Content check](images/campaigns/21-check-content.png)

When the draft is fine the window says "No issues found." If the AI service is not set up (an earlier test run on the test site, before its key was fixed, showed "AI claim check could not run: The AI service did not accept the key. Ask your administrator to check it in Integrations."), the check says so and a banner stays on the campaign; that is a setting for your administrator, not a mistake of yours.

**Open the form** shows the Sales Campaign record (company, name, status, channel, offer, goal, language, audience, minimum fit score,
daily limit, start and end date, pilot, steps table) with the buttons Submit for Approval, Write with AI, Check Content, Analyze with AI:

![Campaign record](images/campaigns/22-campaign-form.png)

### Task C: make an audience

Audiences tab → **New audience**.

![New audience](images/campaigns/23-new-audience.png)

Enter a **Name** (required, "Give the audience a name." if empty), pick who to reach (**Lead Finder leads**, **CRM leads**, **CRM contacts**,
**Customers**, **Saved segment**), narrow with **Where it was found**, **City**, **Industry**, **Minimum fit score**, choose
**Only people with an email**, **Only people with a phone** or **Everyone who matches**, and either **Stays up to date as your records change**
or **I will choose people** (then tick names in the list). A line shows "x people match · y with email · z with phone". Optional: a
**Note** and **Permission for SMS and WhatsApp** (tick only when people really agreed). Press **Save audience**.

![Name required](images/campaigns/24-new-audience-validation.png)

The new audience appears at the top of the list ("counted just now"):

![Audience saved](images/campaigns/26-audiences-after-save.png)

**Edit** opens the same window with the saved values:

![Edit audience](images/campaigns/75-edit-audience.png)

### Common problems
- *Sending is switched off…*: normal on the test site. A manager turns sending on in Sales Agent Settings.
- *0 people* on an audience: loosen a filter, or press **Count again**. The wizard still lets you pick an audience with 0 people (bug C-05).
- *No approved templates yet*: build one in Message templates and approve it first.
- *This could not be loaded.*: reload; if it stays, tell your administrator.

### Good to know
- On a phone (390 px) the page fits, but the Campaigns table scrolls sideways and has no column headings (bug C-02).
- A new campaign is only a draft. A person approves the whole sequence once; later messages follow without asking again, unless the
  campaign is changed after approval, which needs a person again.
- People on the Do-not-contact list, people who opted out and invalid addresses are never messaged.

---

## 2. Signup forms and lists (Capture Studio)

**What this is for.** This is where new contacts come in and where your lists are kept tidy. You can build a signup form for your website, save groups of people for later, import a list you already have, and check that email addresses are real.

**When you would use it.**
- A marketer puts a "Get our newsletter" form on the company website so interested visitors join your list themselves.
- A sales rep gets a spreadsheet of trade-show contacts and imports it so they can be included in a campaign.
- An office manager cleans an old list before a mailing so that wrong addresses do not bounce and hurt your sender reputation.

**What it is for.** Collect people from your website or a page of their own, build saved groups ("segments"), import lists, check
email addresses and connect your own systems. **Who uses it.** Marketing users; managers for saving and publishing.

**How to open it.** Left menu → Campaign → **Signup forms and lists**. Address: `/desk/sales-agent/capture-studio`.

Five tabs: **Forms**, **Segments**, **Import**, **Clean list**, **Developers**. Top buttons: **Campaign Studio**, **Automation Studio**, **Help**.

### Forms

**What this is for.** A form is a signup page or box people fill in themselves. It turns website visitors into contacts without anyone typing them in.

**When you would use it.**
- A marketer wants a newsletter signup on the website.
- A sales rep wants a "request a callback" form to share on social media.

![Forms](images/campaigns/30-capture-forms.png)

Each form is a card with its name, status (Draft or Published), how it is shown ("Hosted page · double opt-in"), number of signups
and confirmed signups, and **Open**. **New form** creates one:

![New form](images/campaigns/35-new-form.png)

| Field | What to enter | Required |
|---|---|---|
| Form name | Your own name for the form | Yes ("Give the form a name.") |
| Status | Draft or Published. Only a published form accepts signups | Draft by default |
| Shown as | Hosted page, Embedded or Popup | Hosted page by default |
| Accent colour, Headline, Short text under the headline, Button | Look and wording; the preview on the right updates as you type | No |
| Fields | Tick the fields to ask (Email, First name, Last name, Phone, Company, City, Industry) and whether each is Required; you can rename each label | Email is always on |
| Agreement: Visitors must tick the agreement, Agreement text | Wording of the consent | No |
| Also offer an SMS opt-in / WhatsApp opt-in | Adds a phone field and a separate tick box | No |
| After they sign up: Ask them to confirm by email | Recommended; nobody is emailed by a campaign until they confirm | No |
| Tags to add | Comma separated; automations and segments can start from a tag | No |
| Thank-you message, Go to this address instead (https) | What visitors see afterwards | No |
| Websites that may show this form | One address per line; empty means any website | No |

Press **Save**. Saving without a name shows "Give the form a name." and puts the cursor in the field:

![Name required](images/campaigns/36-form-save-empty.png)

After saving, **Delete** appears and a **Share it** section gives the address of the page of its own, the script to paste before the
closing body tag of your website (**Copy** buttons), and the note "Publish the form before sharing it." **Recent signups** lists the
last signups ("None yet.").

![Saved form](images/campaigns/37-form-saved.png)

### Segments

**What this is for.** A segment is a saved group of people who match rules you choose, such as "customers in Dhaka who opened an email". It updates as people change.

**When you would use it.**
- A rep wants to message only people who clicked last month.
- A manager wants a group of inactive contacts for a win-back campaign.

![Segments](images/campaigns/31-capture-segments.png)

A segment is a saved set of rules, checked every time it is used, so it is always up to date. Use it as a campaign audience or to
start an automation. Each card shows the people count, the rules in words and **Open** / **Count again**. **New segment**:

![New segment](images/campaigns/38-new-segment.png)

Fill **Segment name** and **Description**, choose **People who meet** *All* or *Any* of the rules, and add rules with **+ Add a rule**
(a new segment starts with "Opened an email in the last 30 days"). Rule types: Joined, Opened an email, Clicked a link, Replied, Was
sent a message, Tag, City, Industry, Where they came from, Fit score, Has an email address, Has a phone number, Agreed to SMS, Agreed
to WhatsApp, Email confirmed, Engagement, Email address check (with "in the last", "not in the last" or "never" and a number of days
where it applies). **×** removes a rule. "Who matches now" shows the count. An empty name shows "Give the segment a name." **Save**
shows "Saved: 0 people".

![Segment saved](images/campaigns/40-segment-saved.png)

An opened segment also has **Tag everyone in it** and **Delete** (not pressed).

### Import

**What this is for.** Import brings a list you already have (a spreadsheet file) into the app so those people can be messaged.

**When you would use it.**
- A rep returns from a trade show with a list of 80 business cards typed into a spreadsheet.
- An office adds an older customer list from a previous system.

![Import](images/campaigns/32-capture-import.png)

Bring in people from a **CSV file** or a **Google Sheet link** (share the sheet as "Anyone with the link, Viewer" first; **Read sheet**).
The first row holds the column names. Opening **What we tell people when we contact them** shows the wording saved with each import.
After choosing a file, match each column to a field (**Email**, **Company**, **Full name**, **First name**, **Last name**, **Phone**,
**Website**, **Address**, **City**, **Country**, **Industry**, **Tags**, or leave out), then fill **Name this import**, **Country of the
phone numbers**, **What are these?** (businesses to review first, or people who already agreed), **Where do they come from?** and
**Say more about the source or how they agreed (required)**.

![File chosen](images/campaigns/42-import-file-chosen.png)

**Check the file** shows what would happen without saving: here "1 will be added", "1 cannot be used" and "1 email address looks wrong
and will be left out", with the rows that cannot be used. "Nothing has been saved yet. People already known are never changed."
Only **Import 1 row** saves (not pressed). **Recent imports** lists earlier imports with New, Known, Skipped, Opted out and **Details**.
An empty link gives "Paste the link of your Google Sheet first."

![Check result](images/campaigns/43-import-preview.png)

### Clean list

**What this is for.** Clean list checks email addresses and shows which ones are wrong or risky, so you do not send to addresses that will bounce.

**When you would use it.**
- A marketer checks a list before a big mailing.
- A rep tests a single address someone gave over the phone.

![Clean list (top part)](images/campaigns/33-capture-clean.png)

Every address is checked before it is emailed: its form, a rule list (disposable, shared mailbox, typo) and whether its domain has a
mail server. An invalid address is never emailed. The page shows the share that can be delivered, the counts (valid, risky, invalid,
not checked yet) and lists of **Invalid: never emailed** and **Risky: emailed, but may not reach a person** addresses with the reason
(only the top of the page is shown, because the lists hold real business addresses).
**Try an address** checks one address you type; a test address answers "Invalid: A reserved test domain that cannot receive mail."

![Try an address](images/campaigns/73-clean-try-address.png)

**Check new addresses** and **Check everyone again** look up every lead's domain (not pressed).

### Developers

**What this is for.** This tab is for the technical person who connects your website or another system so signups arrive automatically. Most business users can skip it.

**When you would use it.**
- A web developer links your own website form to the list.
- An IT person sends signups from another tool into the app.

![Developers](images/campaigns/34-capture-developers.png)

For your own systems. A manager creates an API key and secret under User → API Access and sends it as the `Authorization: token KEY:SECRET`
header. The page lists the calls (check the key, add or update a person, tags, unsubscribe, segments, forms, automations, start an
automation, events, check an email) with a copyable example. Every call is limited to your company and nothing sends a message.
**Webhooks → New webhook** (Name, Address (https), Active, Events such as signup, open, click, reply, unsubscribe):

![New webhook](images/campaigns/74-new-webhook.png)

Each call is signed so you can check it came from us. Addresses must be public https addresses. Saving a webhook was not tested.

### Common problems
- *Give the form a name.* / *Give the segment a name.*: fill the name and save again.
- *That file is too large. Split it into parts of 20,000 rows or fewer.*
- A form that is still a Draft does not accept signups; publish it first (managers).

### Good to know
- Nobody receives a campaign email from a form signup until they confirm, when "Ask them to confirm by email" is ticked.
- Import never changes people who are already known.

---

## 3. Automations (Automation Studio)

**What this is for.** An automation is a set of steps that runs by itself for every person who qualifies: send a message, wait a few days, then act on what they did. It saves you from remembering to follow up with each person.

**When you would use it.**
- A new subscriber should get a welcome email today and a helpful tip three days later, without anyone sending them.
- A rep wants people who have not opened anything for a month to get one gentle "still interested?" message.
- A manager wants a warm lead who clicked a price link to be handed to a sales rep as a task.

**What it is for.** An automation follows people through steps on its own: send a message, wait, branch on what they did, tag them or
hand them to your team. **Who uses it.** Managers build and switch on; others can view.

**How to open it.** Left menu → Campaign → **Automations**. Address: `/desk/sales-agent/automation-studio`.

![Automations list](images/campaigns/03-automation-studio.png)

The list shows one card per automation (name, status Draft or Active, the start event, and the numbers **people**, **in progress**,
**finished**) with **Open** (**View** for people who cannot edit). Empty text: "No automations yet. Start from a ready-made flow and choose
your own templates."

### Task: make an automation
Press **New automation**, enter a **Name** (required: "Give the automation a name."), then either **Start from** a ready-made flow
(*Welcome series*, *Re-engage quiet readers*, *Nurture, then hand to sales*) or leave it empty and choose **Starts when**:
*Someone signs up on a form*, *A tag is added to someone*, *Someone joins a segment*, *A CRM deal changes stage*, *Someone replies to a
message*, *Your system calls the API*, *You enrol people by hand*. Press **Create**.

![Name required](images/campaigns/44-new-automation-validation.png)
![Filled in](images/campaigns/45-new-automation-filled.png)

The editor opens:

![Automation editor](images/campaigns/46-automation-editor.png)

1. Top bar: **←** back to the list, the name (editable), the status and "Saved" (it saves as you work), **−**/**+** zoom, **Fit**
   (shortcut F), **Layout** (top to bottom, or left to right), **Numbers**, and the main button **Switch on** (not pressed).
2. The canvas: coloured steps (TRIGGER, SEND, WAIT, CONDITION, ACTION). A red **!** marks a step that still needs something. **+**
   buttons between steps add a step. Keys: F fit, + and − zoom, Delete removes the step, Esc deselects.
3. The right panel has four tabs:
   - **Step**: settings of the selected step. For a SEND step choose a **Template** (only approved Email, SMS and WhatsApp templates are
     listed). The message is written as a draft for the person and follows your approval, consent, sending hours and pacing rules.
     **Remove this step** deletes the step.
   - **Problems (n)**: what must be fixed before switching on ("Choose a template to send.").
   - **Simulate**: "Follow one person through the flow. Nothing is sent or changed." Choose Yes or No for each decision and press
     **Show the path** to get a timeline.
   - **People**: who is in the automation ("0 people: none yet"; **Enrol a segment** and enrolling by hand appear once it is Active).

![Step settings](images/campaigns/47-automation-step-selected.png)
![Problems](images/campaigns/48-automation-problems.png)
![Simulate result](images/campaigns/51-automation-simulate-result.png)
![People](images/campaigns/50-automation-people.png)
![Left to right layout](images/campaigns/52-automation-layout-horizontal.png)
![Zoomed out](images/campaigns/53-automation-numbers.png)

**What happens next.** Once switched on, the banner reads "This automation is switched on. Changing it switches it off until you check
it and switch it on again." (**Edit (switch off)**). Switching on is a decision by a person; messages still follow consent, approval,
sending hours and the sending switch.

### Common problems
- *Problems (1)* or a red **!**: choose a template for each SEND step.
- You cannot edit an Active automation: press **Edit (switch off)** first.

### Good to know
- Simulation is safe: nothing is sent and nobody is changed.
- "Wait up to (days) before saying No" on a condition means *Yes* is decided at once when the person already did it, and *No* only after
  the waiting days.

---

## 4. Message templates (Sales Templates)

**What this is for.** A template is a message you write and approve once, then reuse. It keeps wording consistent, lets you add each person's name automatically and makes sure every email carries your address and an unsubscribe link.

**When you would use it.**
- A rep needs one polite introduction email that many people can receive, each with their own name filled in.
- A manager wants only approved wording used in customer messages, so every template waits for approval first.
- A team wants to try two subject lines and see which one gets more opens.

**What it is for.** Write email, SMS, WhatsApp and LinkedIn messages once, approve them, and use them in any campaign or automation.
**Who uses it.** Sales users write; a manager approves.

**How to open it.** Left menu → Campaign → **Message templates**. Address: `/desk/sales-agent/sales-templates`.

![Message templates](images/campaigns/04-sales-templates.png)

*(This screenshot was taken before the margin fix C-01; the heading and button now have side space.)*

### The library
1. **New template** (top right).
2. Filters: channel chips **All**, **Email**, **SMS**, **WhatsApp**, **LinkedIn**; status chips **Any status**, **Draft**, **Approved**;
   a **Search** box. "No templates match these filters. Try "All" or clear the search." when nothing fits.

   ![No match](images/campaigns/54-templates-no-match.png)
3. Each card shows the channel, status (Approved or Draft), name, subject, a preview of the text, age and the buttons
   **Edit**, **Duplicate**, **Use in campaign** and **Retire** (not pressed).

### Task: make a template
Press **New template**:

![New template](images/campaigns/55-new-template-dialog.png)

Enter a **Name** (required: "Give the template a name."), **Channel** (Email, SMS, WhatsApp, LinkedIn), **Language** (English, Bangla) and
**Start from** a blank template or a ready-made one (Post-demo follow-up, Stalled deal revival, Event or webinar invite, Renewal
reminder, New lead welcome). Press **Create and open**.

![Name required](images/campaigns/56-new-template-validation.png)

The builder has three areas:

![Template builder](images/campaigns/57-template-builder.png)

- **Left**: **Blocks** (Heading, Text, Image, Button, Columns, Divider, Product card, Dynamic content, Signature, Social links; click one
  or drag it onto the message), **Fields** (merge fields such as the first name; click into the text first), **Templates**, and
  **Saved sections** (Signature card, Booking call to action, Follow us).

  ![Fields](images/campaigns/61-builder-fields.png)
- **Middle**: "To fix before this can be approved" (for example "The email needs a subject."), the **Subject line** with a character count,
  **Preheader**, **From** (your company sender, set in Integrations), and the message. Merge fields look like `{{first_name|there}}`
  where the word after `|` is the fallback. Selecting a block shows small icons to move, duplicate, save as a section or delete it,
  and its settings below (a button's link must start with https://; "Block 4: the button link must start with https://." is shown
  until it does).

  ![Button block](images/campaigns/58-template-button-block.png)
- **Right**: **AI drafting** ("Writes from your approved facts only": goal, language, tone and **Draft with AI**; "Turn on AI in Sales Agent
  Settings to draft with AI." when AI is off), **Subject lines · A/B test** (**+ Add a variant**), **Agent actions on send** (personalize
  from CRM data, hand off hot replies, best-time sending is not available yet, follow up automatically) and **Pre-send checks** (a
  tick list: unsubscribe link and address in the footer, subject 60 characters or fewer, merge-field fallbacks, image alt text, https links,
  a button, no placeholders, spam score).

Top bar: **Preview**, **Send test**, **Save template** and **Approve**, plus **Language**, and **Preview as** Desktop or Mobile.
**Save template** shows "Saved"; the status line reads "DRAFT · saved hh:mm" or "Unsaved changes", and "n to fix" counts the open problems.

![Saved](images/campaigns/59-template-saved.png)

**Preview** opens the message with sample values (Rahim, Acme Foods) in Desktop or Mobile:

![Preview](images/campaigns/60-template-preview.png)
![Mobile preview](images/campaigns/62-builder-mobile-preview.png)

**Approve** makes the template usable in campaigns (for WhatsApp the screen says it is also submitted to Meta for review);
**Send test** emails a sample. Neither was pressed. A template that is changed after approval must be approved again
("Changed after approval: approve it again before it is used.").

### Common problems
- "n to fix": read the red box in the middle and fix each line (subject, https link, placeholders).
- "Turn on AI in Sales Agent Settings to draft with AI.": AI is off for this company.

### Good to know
- Only **Approved** templates can be chosen in a campaign or automation.
- The footer with your business name, address and an unsubscribe link is added automatically.

---

## 5. Messages sent (Sales Outreach Message)

**What this is for.** This list is the record of every single message prepared for one person: written, approved, sent or stopped. It lets you see exactly what a particular person was or will be sent.

**When you would use it.**
- A manager checks the drafts a campaign wrote and approves the good ones.
- A rep wants to see what was sent to one customer before calling them.
- Someone investigates why a message failed and reads the reason shown on it.

**What it is.** The record of each single message a campaign or automation prepared for one person: a draft, then approved, then sent
(or a dry run, failed, cancelled). **How records appear.** The app creates them when a campaign writes its drafts; people do not add them
by hand. **Who sees it.** Sales Agent users and managers (read, write, create); admins and System Manager can also delete.

**How to open it.** Left menu → Campaign → **Messages sent**. Address: `/desk/sales-agent/sales-outreach-message`.

![Messages sent list](images/campaigns/05-messages-list.png)

On the test site the list is empty ("No Sales Outreach Message created") because sending is off and no campaign was started.
The list has the usual filter row (ID, Company), **Filter** and sorting. Once records exist it shows Campaign, Prospect, Channel and
Status with colour dots (Draft orange, Approved blue, Sent green, Dry Run grey, Failed red, Cancelled dark grey). Ticking rows adds an
**Approve** action to the Actions menu.

There is no Add button here: messages are written by campaigns and automations, not by hand (bug C-04, fixed in `1ef4a87`, shows after the next deploy). Before the fix the button opened an almost empty form that could not be saved:

![New message form](images/campaigns/67-message-new.png)

### Fields (from the record definition; an existing record could not be opened because the list is empty)

| Label | What it shows | Required |
|---|---|---|
| Company | Your company (set by the app) | Yes |
| Campaign | The campaign it belongs to | Yes |
| Member | The campaign member (one person in the campaign) | Yes |
| Prospect | The lead it is for | No |
| Step No | Which step of the sequence | No |
| Channel | Email, SMS, WhatsApp, Messenger, Instagram, Web Chat, Call Task, LinkedIn | No (Email) |
| Status | Draft, Approved, Sent, Dry Run, Failed, Cancelled (read only) | Set by the app |
| Recipient | Where it went (read only) | No |
| Approved By | The person who approved it (read only) | No |
| Sent On | When it was sent (read only) | No |
| Idempotency Key | Technical key that stops a message going out twice (read only) | No |
| Subject, Body | The text of the message | Yes |
| Subject variant | Which A/B subject line (read only) | No |
| Ai Generated | Ticked when the opening line was written by AI; the form then says to check it before approving | No |
| Answer to a Reply, In Reply To | Set when the message answers a reply | No |
| Sent Under Policy (No Person) | Ticked when autopilot sent it without a person | No |
| WhatsApp Template, WhatsApp Template Values | The approved WhatsApp template used | No |
| Error | Why a failed message failed | No |

**Statuses.** *Draft*: written, waiting for a person. *Approved*: a person approved it. *Sent*: handed to the sending service.
*Dry Run*: sending is off, so it was only simulated. *Failed*: see Error. *Cancelled*: stopped before it went out.

**Buttons.** On a Draft the form shows **Approve** (marks the message approved; not pressed). Messages that are not Draft are read only.

**Not tested:** an existing record, because none exist on the test site.

---

## 6. Do-not-contact list (Sales Suppression Entry)

**What this is for.** This is your protection list. Anyone, any address or any whole company domain listed here is skipped by every campaign and automation, so you never message someone who asked you to stop.

**When you would use it.**
- A customer replies "please stop emailing me", and a rep adds them so nobody contacts them again.
- A company asks you not to contact anyone at their domain, so you block the whole domain at once.
- A manager checks the list before a large mailing to confirm that opt-outs and bounced addresses are covered.

**What it is.** People, addresses or domains that must never be contacted. Campaigns, automations and imports skip them.
**How records appear.** A person adds one here, or the app adds one when someone unsubscribes, complains or an address bounces (the
Reason column on the test site shows both Manual and Unsubscribed entries).
**Who sees it.** Users and managers can read, change and add; only admins can delete.

**How to open it.** Left menu → Campaign → **Do-not-contact list**. Address: `/desk/sales-agent/sales-suppression-entry`.

![Do-not-contact list](images/campaigns/06-suppression-list.png)

The banner says "People who must never be contacted. Add someone here and they are skipped everywhere." Columns: **Display value** (masked, like
`z***@example.com` or `+880********02`), **Entry type** (Email, Phone, Domain), **Reason** and **Active** (tick). The filter row
searches by ID, Company and Display Value. **Add Sales Suppression Entry** (top right) opens the form.

### Fields

![New entry](images/campaigns/63-suppression-new.png)

| Label | What to enter or what it shows | Required | Example |
|---|---|---|---|
| Company | Your company (filled in) | Yes | Reckon Technologies Ltd. |
| Entry Type | Email, Phone or Domain | Yes | Email |
| Value | The address, number or domain. Stored in a normalised form and shown masked in lists | Yes | man-campaigns-test@example.com |
| Display Value | The masked version (read only) | Set by the app | m***@example.com |
| Value Hash | Technical fingerprint used for matching (read only) | Set by the app | |
| Channel | All, Email, SMS, WhatsApp | No (All) | All |
| Reason | Unsubscribed, Complaint, Bounced, Manual, Do Not Contact | No (Manual) | Manual |
| Active | Ticked = the entry blocks contact. Untick to lift it | No (ticked) | |
| Source | Free text: where this came from | No | Asked by phone |

Saving with no Value shows "Missing Fields: Value is required." and a bad email is refused with "not-an-email is not a valid email."

![Missing value](images/campaigns/64-suppression-validation.png)
![Bad email](images/campaigns/65-suppression-invalid-email.png)

After saving the record gets a number like DNC-01631 and the title is the masked value. Adding the same value again is refused: "This value is
already on the suppression list (DNC-01631)."

![Saved entry](images/campaigns/66-suppression-saved.png)
![Duplicate](images/campaigns/68-suppression-duplicate.png)

**Related records.** Checked by every send, import and automation. The usual form tools are on the right (Assign, Attachments, Tags, Share)
and a comment box at the bottom.

**Not tested:** unticking **Active** and **Delete** (these change the protection for a real address).

---

## Phone width (390 px)

The Campaign Studio fits the screen and the cards stack. The Campaigns table loses its column headings and scrolls sideways (bug C-02).
Only this page was tested at phone width.

![Campaign Studio on a phone](images/campaigns/70-mobile-campaign-studio.png)
![Campaigns tab on a phone](images/campaigns/71-mobile-campaigns-tab.png)
