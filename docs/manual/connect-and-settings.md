# Connect and settings

## Overview

These seven pages are the control room of the Sales Agent. This is where you connect the tools your leads use (WhatsApp, email, Facebook and more), decide how much the agent may do on its own, keep an eye on what it is doing and what it costs, and look after people's data. You set most of it up once, then come back when something changes or something looks wrong. Everything on these pages is about your own company; other companies on the platform never see it.

This chapter covers the seven pages under **Connect and settings** in the Sales Agent menu:

| Menu label | What it is | Section |
|---|---|---|
| Integrations | Connect channels and services (WhatsApp, Facebook, email, AI and more) | 1 |
| Chrome extension | Let your team save businesses from Chrome ("Save to Reckon") | 2 |
| Settings | The Sales Agent Settings record of your company | 3 |
| Agent Runs | What the Sales Agent is doing step by step | 4 |
| Costs and Usage | What pictures and videos cost this month | 5 |
| Health check | Is everything working? | 6 |
| Data protection | Your contact rules and erasing a person's data | 7 |

How this chapter was made: every page was opened on the test site (the sandbox) and used with a signed-in System Admin of the
company "Reckon Technologies Ltd.". Nothing was saved, connected, switched off, created or deleted while testing. Buttons that
would do that are described from their labels and marked **not pressed**. Problems found are listed in
[connect-and-settings-bugs.md](connect-and-settings-bugs.md).

Who can do what (as seen on screen):

- **Admin or manager**: can change settings, switch the extension on or off, save the rules, and see costs.
- **Everyone else on the team**: sees the pages but boxes are greyed out, and some pages say "Only admins and managers can change these rules."
- **System provider** (the company that runs the platform for you): also sees a **System provider** group of cards on Integrations and the "Whole site" view on Health check. A normal customer does not see these.

---

## 1. Integrations

**What this is for.** Integrations is the list of every channel and service the Sales Agent can use to reach people or to do its work: chat and social accounts, email, phone, the AI itself and your online shop. Each one is a card that shows plainly whether it works, needs attention or is not set up yet.

**When you would use it.**
- A sales rep wants to answer WhatsApp messages inside the Sales Agent and checks that WhatsApp is connected.
- A manager sees a card marked **Needs attention** and opens it to find out what to fix, or what to ask the IT person.
- The owner wants to know how many messages and AI calls the company may still use today and this month.

**In short.** One place to connect the channels and services your leads and agents use: chat, WhatsApp, social pages, calls, SMS, email,
online shops, delivery companies and the AI. Each one feeds **Conversations** and the agents.
**Who uses it.** Admins and managers (people with other roles can look, but not change).

**How to open it.** Sales Agent menu → **Connect and settings** → **Integrations**.

### Screen tour

![Integrations page, top](images/connect-and-settings/01-integrations-top.png)

1. **Page buttons (top right):** **Conversations** opens the Inbox, **Agent Studio** opens the Sales Agent home, **Help** opens a short guide for the page.
2. **Company:** the company you are looking at. A System Admin gets a drop-down with every company (16 on the test site; not changed during testing).
3. **Three counters:** *connected*, *need attention*, *not connected*. They count the cards below.
4. **Limits and capacity** (click the title to fold it): how much you may send and ask the AI this month.
   *Sending* shows **Messages today**, **Messages in the last hour** and **Messages this month**; *AI* shows the AI in use and **AI calls this month**.
   A red line appears here if the AI is paused (see Common problems).
5. **System provider setup** (only the system provider sees it): a five-item checklist, the addresses to paste into the Meta and LinkedIn apps, and a button to make a new webhook verify token.
6. **Yellow banner "Dry run is on…":** while the Dry run switch is on in Settings, approved messages are recorded but not delivered.
7. **Group tabs:** **All**, **Messaging**, **Social & leads**, **Calls & SMS**, **Email**, **AI & team**, **Online shop**, **System provider**.
8. **Status chips:** **All status**, **Connected**, **Not connected**, **Needs attention**, **Unavailable**, each with a count. They combine with the group tab.
9. **Search integrations:** type part of a name or description.
10. **Cards:** one per service. A card shows the name, one line about it and a status at the bottom: **Connected**, **Not connected**, **Needs attention** or **Unavailable**, with a short note (for example the account name) and **Set up** or **Manage**.

![Filtered to Social & leads](images/connect-and-settings/02-integrations-filter-social.png)

On the test site there were 46 cards (15 connected, 22 not connected, 8 need attention, 1 unavailable). The groups held: Messaging 3, Social & leads 8, Calls & SMS 3, Email 3, AI & team 3, Online shop 7, System provider 19.

### Tasks

**Find one integration.** Click a group tab, or type in **Search integrations**. Typing "mail" shows 4 cards. If nothing matches you see "No integration matches."

![Search for mail](images/connect-and-settings/03-integrations-search.png)

**See what needs attention.** Click the **Needs attention** chip. Open the card and read the sentence in the panel; it says what to do in plain words (for example "Facebook no longer accepts this connection. Sign in with Facebook again.").

**Open a card's panel.** Click the card (or tab to it and press Enter). A panel slides in from the right. Close it with the **×** button or the Escape key.
Every panel starts with a box **Ask your IT person for**: a short list of what you must get from the person who looks after your accounts, and a button **Copy a message for your IT person** that puts a ready-made request on your clipboard (pressed once, it copies only; nothing is sent).

![AI model panel](images/connect-and-settings/06-panel-ai-model.png)

What the panels contain (all 46 were opened and read; none was saved):

| Card | What the panel offers |
|---|---|
| AI autopilot & team | Switches: **Answer simple chat questions at once**, **Also answer WhatsApp (inside the 24-hour window)**, **Answer buying comments on our posts with one private message**, **CRM copilot**; a list **Sales team (one email per line)**; how calls and follow-ups are shared; **Remind the salesperson when a chat waits longer than (minutes, 0 = off)**; **Save**. |
| AI model | Read only: provider, model and status. The AI is chosen by your system provider. |
| Website chat is now in Conversations | A pointer: **Open Chat and channels**, and **Show the old settings**. |
| WhatsApp | **Connect WhatsApp with Facebook**, the account in use, a switch, **Save**. |
| WhatChimp | Choose what WhatsApp sends through; API token and phone number ID. |
| Facebook & Messenger, Instagram, LinkedIn pages | **Sign in** buttons, a list of connected pages/accounts each with a **Test** button and on/off switches. |
| Meta lead ads, LinkedIn lead forms | How it works and a **Connect lead forms** button. |
| X, TikTok, YouTube Shorts | A **Post for me** switch and the steps that must happen first (the posts go out by hand until the platform approves the app). |
| Twilio, AI voice assistant, SMS (Bangladesh), Office phone (Asterisk) | Account numbers, keys (shown as dots, never in clear), phone numbers, how calls and SMS go out, call recording, calling hours. |
| Email, Brevo, Twilio SendGrid | Which service sends your email, sender address, sending pace, keys, and buttons **Check the tracking domain** and **Check email health (SPF, DKIM, DMARC)**. |
| Shopify, WooCommerce, BigCommerce | Shows Connected / Last synced; boxes to replace the saved keys; **Test and save**, **Test connection**, **Sync now**, **Disconnect**. Read only: the assistant never creates or changes an order. |
| Your products | How many products the assistant can sell and the price list; **Open Products and stock**. |
| RedX, Steadfast, Pathao | Parcel-status connections: token or keys and **Test and save**. |
| System provider group (AI provider and model, Meta app, LinkedIn app, Call transcription, OpenAI, Local AI server, Google Places, SerpAPI, Apify, Scrapingdog, ScrapingBee, Brave Search, Google Search, Lead routing, Website research, Social publishing, Email delivery events, Plans and limits, Experimental browsers) | Platform-wide keys and rules. Only the system provider sees them. |

![A panel with keys and a Save button](images/connect-and-settings/07-panel-sendgrid.png)
![A shop panel](images/connect-and-settings/08-panel-woocommerce.png)
![AI autopilot panel](images/connect-and-settings/09-panel-autopilot.png)
![The system provider group](images/connect-and-settings/10-panel-system-provider.png)

**Connect a service (steps, not pressed).** Open the card → read **Ask your IT person for** → press **Copy a message for your IT person** and send it → when you have the values, type or paste them in the panel (key boxes show dots and "Saved · type to replace" once saved) → **Save**, then **Test** where there is one. For Facebook, Instagram, LinkedIn and WhatsApp you press the **Sign in/Connect** button and approve on the provider's own page.
*Not tested:* **Save**, **Test**, **Test and save**, **Connect…**, **Sync now** and **Disconnect** were not pressed, because they store keys, call the provider or disconnect a real account.

**Read the system provider checklist.** Click the **System provider setup** strip (only the system provider sees it).

![System provider setup](images/connect-and-settings/05-integrations-provider-setup.png)

### What happens next

- **Save** stores the values for your company only. Keys are saved encrypted and never shown again.
- Dry run (a Sales Agent Settings switch) decides whether approved messages really leave: while it is on they are only recorded.
- Posts and messages still need a person's approval; connecting a channel does not send anything by itself.

### Common problems

| You see | What to do |
|---|---|
| "Facebook no longer accepts this connection. Sign in with Facebook again." | Open **Facebook & Messenger**, press the sign-in button, tick your Pages. |
| "Facebook did not allow this. Ask your system provider to check the Meta app, then sign in with Facebook again." | The platform's Meta app needs fixing first; ask your system provider. |
| "The service did not accept the saved key or sign-in. Check it in this panel, or sign in again." | Type the key again and Save. |
| "Facebook asked us to slow down. Try again in a few minutes." / "We could not reach the service." | Wait and press **Test** again. |
| Red line "AI is paused. The AI key is not valid. Ask your administrator to update it." in Limits and capacity | The AI key at your system provider is no longer accepted. The AI model card may still say Connected (known problem, see bugs). |
| Shopify "Shopify refused access. Check the app's read scopes (products, inventory, orders)." | Give the app read access to products, inventory and orders in Shopify, then save the keys again. |
| A card says **Unavailable** (for example *AI voice assistant*: "Connect Twilio first.") | Connect the service it names first. |

### Good to know

- All sending limits shown (50 a day, 30 an hour, 1,000 a month on the test site) are per company.
- Key boxes are never filled for you; if a browser offers to fill a sign-in, say no. (Before a fix made during this test, a browser could put the user name "Administrator" into plain boxes.)
- **Phone width (390 px):** the page works; counters stack, the limits panel stays readable and a card opens a full-width panel. No sideways scrolling.

![Phone](images/connect-and-settings/11-integrations-phone.png)
![Phone: a panel open](images/connect-and-settings/12-integrations-phone-panel.png)

- **Keyboard:** Tab reaches every card; Enter opens its panel; Escape closes it.

---

## 2. Chrome extension (Save to Reckon)

**What this is for.** This page lets your team save a business they are looking at in Chrome straight into the review list, without copying and pasting. Each computer gets its own connection, and you can switch every connection off in one press.

**When you would use it.**
- A sales rep finds a promising shop on a website and saves it to the review list in two clicks.
- A manager connects a new laptop for a new team member, or switches off the connection of a laptop that was lost.
- The owner checks how many businesses were saved today against the plan limits.

**In short.** Lets people on your team press **Save** on a business page in Chrome and have the business appear in **Review new leads**. A person still approves every business before anything is sent to it. Every business saved this way counts as one result in your plan's monthly discovery allowance.
**Who uses it.** Admins and managers switch it on and see everyone's connections; each team member creates a connection for their own computer.

**How to open it.** Sales Agent menu → **Connect and settings** → **Chrome extension** (the page title reads "Save to Reckon (Chrome extension)"). The top-right button **Review new leads** opens the review list.

### Screen tour

![Chrome extension page](images/connect-and-settings/20-extension-top.png)

1. **Allow the Chrome extension for this company:** the master switch (admins and managers only). When it is off, nobody can create a connection and the extension does nothing. Below it, a yellow note says the legal check of Google's terms is not finished: use it only for businesses your team would look up by hand anyway, not for bulk copying.
2. **Connect the extension:** a box **A name for this computer, for example: Rahim's laptop** and the button **Create connection**. One connection per computer. It stops working after 90 days or when you switch it off.
3. **Your connections** (or **Everyone's connections** if you tick **Show everyone's in this company**, admins and managers only): columns **Name, Owner, Created, Last used, Ends on, What it can do, Status**. Status is **Active**, **Switched off** or **Ended**. An active row has a **Switch off** button. Below the table, **Switch off all my connections** (or **Switch off everyone's connections**).
4. **Use today, against the limits** (admins and managers, when the extension is on): bars for *Businesses saved*, *Place look-ups* and *All extension calls*, each *this hour* and *today* (counts restart every hour and every day, UTC), and **Monthly discovery allowance used by your plan**.
5. **How to install and connect:** five numbered steps and a note on what the extension reads (only the address and title of the tab you press Save on, and what you type).

![Limits and install steps](images/connect-and-settings/22-extension-usage-and-steps.png)

### Tasks

**Switch the extension on or off for the company (not pressed).** Tick or untick **Allow the Chrome extension for this company**. A green message says "The extension is now allowed." or "The extension is now switched off."

**Connect a computer (name checks tested; creating not pressed).**
1. Type a name such as "Rahim's laptop" in the box.
2. Press **Create connection**.
3. A box appears: **Copy this secret code now. It is shown only once and cannot be shown again.** Press **Copy the code** and **Copy the address**, then **I have copied it, hide it**.
4. Open the extension in Chrome, paste both, press **Connect**.

Tested: pressing **Create connection** with an empty name shows "Give this connection a name first." under the box and puts the cursor there. A name containing < or > shows "Use letters and numbers for the name. The signs < and > are not allowed." No connection was created.

![Name needed](images/connect-and-settings/21-extension-name-required.png)

**Switch off one computer or all (not pressed).** Press **Switch off** on the row; a question asks "Switch off “…”? The extension on that computer stops working until you connect it again." Confirm to proceed. **Switch off all my connections** asks the same for the whole list.

**See everyone's connections (admin/manager).** Tick **Show everyone's in this company**; the heading changes to **Everyone's connections**.

### What happens next

The extension sends saved businesses to **Review new leads**; nothing is sent to the business. Each save uses one result from the monthly discovery allowance. After 90 days the connection ends by itself ("Ended").

### Common problems

- "This page could not be loaded. Ask a Sales Agent admin to check your access and your plan." You may not have the right role, or the plan does not include the extension.
- "It is off now, so nobody can create a connection and the extension does nothing." Ask an admin or manager to switch the master switch on.
- "Only a Sales Agent admin or manager can change this." You can see the page but not change the switch.

### Good to know

- The secret code is shown once, never stored, and never appears in this manual.
- **Phone width:** the page fits; the table scrolls sideways inside its card.

![Phone](images/connect-and-settings/23-extension-phone.png)

- **Keyboard:** Tab moves from the name box to **Create connection**; every control shows a clear purple focus ring.

---

## 3. Settings (Sales Agent Settings)

**What this is for.** Settings holds the rules of the Sales Agent for your company: what you sell, how much it may do without asking, when it may propose meetings, and how carefully it sends email. It is one form per company.

**When you would use it.**
- The owner describes what the company sells so drafted messages sound right.
- A manager keeps **dry run** on while the team is learning, then switches real sending on when ready.
- A sales lead sets meeting days and hours so the agent only proposes times that suit the team.

**In short.** The settings record for one company: how much the Sales Agent may send, which AI and channels it uses, autopilot rules, plan limits, meetings and email safety. Each company has exactly one, named after the company.
**Who uses it.** Admins and managers.

**How to open it.** Sales Agent menu → **Connect and settings** → **Settings**. This opens a list with one row per company (16 on the test site: Company, Status = Enabled, ID, last updated). Click your company to open its form.

![List](images/connect-and-settings/40-settings-list.png)

![Form: top](images/connect-and-settings/41-settings-form-top.png)

### Form tour

At the top: the company, the **Enabled** checkbox, **What Your Company Sells** and **Default Language**. Then sections you can fold open: **Outreach Safety, AI, Website chat, Save to Reckon (browser extension), Conversations: AI autopilot and team, Twilio, Email sending, More agents, Autopilot, Agent Autopilot, AI Scoring & Replies, Channels, Plan Limits, Meetings, Phone system, Email safety and deliverability**. The right column offers Assign, Attachments, Tags and Share, and below the form you find Comments and Activity (who changed what and when). **Save** is the top-right button; the arrows next to it open the previous or next company.

The fields you will use most (all fields were read; many are better set from the **Integrations** panels):

| Section | Field (label on screen) | What it does | Seen on the test site |
|---|---|---|---|
| top | Enabled | Switches the Sales Agent on for this company | ticked |
| top | What Your Company Sells | Plain facts used to explain fit and draft messages | empty |
| top | Default Language | Language of drafts | en |
| Outreach Safety | Outbound Sending Enabled | Off by default. While off, approved messages are only recorded (dry run) | off |
| Outreach Safety | Human Approval Required | A person approves each message | on |
| Outreach Safety | Pause All Outbound Activity | Emergency stop | off |
| Outreach Safety | Daily Message Limit | Messages per day | 50 |
| Outreach Safety | Sender Name / Postal Address for Email Footer | Shown in emails | filled |
| AI | Use AI (Claude) | Turns the AI on | on |
| AI | AI provider (and model, own key, own address) | Set by the system provider only; empty means the platform AI | empty |
| Website chat | Chat title, Welcome message, Websites allowed to show the chat | Look of the chat; one website per line | — |
| Save to Reckon (browser extension) | Let my team save businesses with the Save to Reckon browser extension | Same switch as the Chrome extension page | on |
| Save to Reckon (browser extension) | Your own Google Places API key | Billed to your own Google account | shown as hidden dots |
| Conversations: AI autopilot and team | Sales team, Calls and follow-ups go to | Team and routing | — |
| Twilio / Phone system | Account, phone number, call recording, ARI/PBX details | Calls and SMS | — |
| Email sending | Send email through, Send from Email Account, tracking, Seconds between messages (45), Messages per hour (30) | How and how fast email goes | System Email |
| Autopilot | Auto-Approve Strong Prospects; Minimum Fit Score (60); Minimum Evidence Confidence (40); Auto-Approvals per Day (50) | Approve strong leads without review | on |
| Agent Autopilot | Autopilot; Leads to find per week (50); Approved leads before a campaign (5); AI confidence needed to act (80) | Let agents work on their own | on |
| AI Scoring & Replies | AI Share of Combined Score (30), Task Due in (Days) | Scoring and follow-up tasks | — |
| Channels | SMS provider, SMS sender, WhatsApp account | Channels | — |
| Plan Limits | Monthly Discovery / Research / AI / Message / Support AI Limit | 0 = use the platform default | 0 |
| Meetings | Meeting days, Meeting hours, Meeting length (minutes), Video meeting link | When the agent may propose meetings | Sun–Thu, 10:00-17:00, 30 |
| Email safety and deliverability | Only send to the allowlist, Allowlist, Warm up the sending domain, Warm-up emails on day one (20), Warm-up daily growth (20), First real send, Keep conversations for (months) (24) | Safe first launch and warm-up | warm-up on |

![AI and extension sections](images/connect-and-settings/43-settings-ai.png)
![Autopilot](images/connect-and-settings/46-settings-autopilot.png)
![Meetings, phone and email safety](images/connect-and-settings/44-settings-meetings-phone-email.png)
![Email safety](images/connect-and-settings/45-settings-email-safety.png)

Key boxes (passwords, API keys, tokens) show hidden dots and the eye icon; they are never captured in this manual.

### Status

The title shows an **Enabled** badge when the **Enabled** box is ticked. This is the only status the form shows.

### Tasks (not pressed: nothing was saved)

- **Turn on real sending:** tick **Outbound Sending Enabled**, then **Save**. Until you do, the Integrations banner says "Dry run is on".
- **Stop everything quickly:** tick **Pause All Outbound Activity**, **Save**.
- **Change daily limits:** edit **Daily Message Limit** or **Messages per hour, per channel**, **Save**.
- Opening the form and leaving it did not mark it as changed. *Not tested:* **Save**, **Add Sales Agent Settings** (creating a second company record).

### Good to know

- Who creates a company's record and how new companies get one was not tested.
- The Integrations panels save into this same record, so a value changed there shows here too.
- Known problem: five plain fields held the user name "Administrator" (see bugs CS-001). Do not leave those values in place; clear them and save.

---

## 4. Agent Runs

**What this is for.** Agent Runs shows the jobs the Sales Agent worked on, step by step, with a plain status for each: done, waiting for you, stopped or did not work. It answers the question "what is the agent doing right now?".

**When you would use it.**
- A manager asked for a campaign yesterday and wants to see whether it finished.
- A sales rep sees a run marked **Waiting for you** and goes to approve it.
- Someone reports a missing result and the manager opens the steps to see where it stopped.

**In short.** Shows the work the Sales Agent has done for you, each as a card with its steps, so you can see, stop or repeat a run.
**Who uses it.** Admins and managers.

**How to open it.** Sales Agent menu → **Connect and settings** → **Agent Runs**. The top-right button **Approval Inbox** opens decisions waiting for you.

### Screen tour

![Agent Runs list](images/connect-and-settings/30-agent-runs-list.png)

1. Heading **What the Sales Agent is doing**.
2. One card per run: the task name, a coloured status, and **About $x** when a cost is known, with a button **See the steps**. The 30 latest runs show. Statuses: **Waiting to start**, **Working**, **Waiting for you**, **Done**, **Did not work**, **Stopped**, **Took too long**.
3. If nothing ran yet: "Nothing has run yet. When the Sales Agent works on a campaign for you, each step shows here."

### Tasks

**See the steps of a run.** Press **See the steps**. You see **← All runs**, the task name with its status and one line per step (number, action name, status). A run that is **Stopped** also says "Cancelled by a person."

![A finished run](images/connect-and-settings/31-agent-run-detail-done.png)
![A stopped run](images/connect-and-settings/31-agent-run-detail-stopped.png)

**Go back.** Press **← All runs** (the address no longer gets a "#" after the fix made during this test).

**Stop a run that is still going (not pressed; no run was active).** On the run's page press **Stop this run** → a question "Stop this run? Work that is already done stays. Nothing more will be sent." → **Stop it**. A message says "Stopped."

**Try a failed run again (not pressed; no run had failed).** Press **Try again** (shown only for **Did not work** and **Took too long**) → "The Sales Agent will start a new run for the steps that did not finish." → **Try again**.

**A run waiting for you.** The page shows "This run is waiting for your decision: …" and **Go to the Approval Inbox**.

### What happens next

Stopping keeps work already done and prevents further sending. A run that waits for a decision stays until a person decides in the Approval Inbox. The list refreshes each time you open the page.

### Common problems

- "This could not be shown. Please refresh the page." The list could not load; reload the page.
- "Loading…" that does not end: reload.

### Good to know

- The test site had 4 runs, all sandbox tests (2 "Sandbox smoke test of the agent runtime", "Sandbox smoke test 2" Done, "Sandbox cancel test" Stopped), each with the single step **Make a picture**.
- The step page shows no times or costs on these runs.
- Phone width: cards stack and fit.

![Phone](images/connect-and-settings/32-agent-runs-phone.png)

---

## 5. Costs and Usage

**What this is for.** Costs and Usage shows how much money the pictures, videos, voice and text made by the agent cost this month, against the monthly limit you set. It stops surprises on the bill.

**When you would use it.**
- The owner checks halfway through the month how much of the budget is used.
- A marketing lead sees that videos cost the most and decides to make fewer of them.
- A manager raises the limit for one busy month.

**In short.** Shows what pictures and videos cost this month against your monthly limit.
**Who uses it.** Admins and managers only (others see "This could not be shown. Only admins and managers can see costs.").

**How to open it.** Sales Agent menu → **Connect and settings** → **Costs and Usage**. The top-right button **Media Studio** opens Media Studio.

### Screen tour

![Costs and Usage](images/connect-and-settings/50-usage-overview.png)

1. **This month (2026-12):** the month shown.
2. **Four tiles:** **Spent or set aside** (money used plus work that has started and is not finished), **Left to use**, **Monthly limit**, **Pictures and videos made**.
3. **Bar "0% of the limit used"** and the button **Change the limit**. The bar is marked as over the limit at 100%.
4. **Where it went:** one line each for Pictures, Videos, Voice, Text with the amount. When nothing was spent you see "Nothing has been spent this month."

### Tasks

**Check the month.** Open the page; read the tiles.
**Change the limit.** Press **Change the limit**. It opens **Media Studio** (on its first tab, **Make something**). The budget is on the **Your brand** tab, so click that tab. *(Saving a new limit was not tested.)*

![Where Change the limit goes](images/connect-and-settings/51-usage-change-limit-target.png)

### Good to know

- Amounts show in the company currency (USD 5.00 limit on the test site). The page counts media only; text and AI chat costs are in **Integrations → Limits and capacity** (AI calls).
- On the test site 23 pictures and videos were made at USD 0.00 (test provider).
- Phone width: tiles stack and fit.

![Phone](images/connect-and-settings/52-usage-phone.png)

---

## 6. Health check

**What this is for.** Health check is a one-page answer to "is everything working?". It lists the agent's background work, Google Drive, posting, and recent errors, each with a colour and a short sentence.

**When you would use it.**
- A manager sees that posts did not go out and checks here before calling the IT person.
- The IT person opens it after an update to confirm nothing is failing.
- The owner looks once a week to be sure the system is healthy.

**In short.** One screen that says whether the Sales Agent is working and whether anything needs a person. It only reads: counts, ages and costs, never your customers' content.
**Who uses it.** Admins and managers. A manager sees their own company; a System Manager sees **Whole site**.

**How to open it.** Sales Agent menu → **Connect and settings** → **Health check**. Top-right button **Refresh**.

### Screen tour

![Health check](images/connect-and-settings/60-health-check.png)

1. **Heading:** "Whole site" (System Manager) or "Your company: name".
2. **Needs attention (yellow) or "Everything looks fine."** Each yellow line says what is wrong and what to do. On the test site: "23 background jobs have failed. Open the failed jobs and the Error Log."
3. **Seven cards**, each with a coloured dot (green fine, amber a warning, red a problem). Hover a card to see what it measures:
   - **AI agent runs:** running now, waiting for a person, look stuck, % failed recently (runs of the last week).
   - **Google Drive:** Connected, or "need to reconnect"; saves that failed today.
   - **Posting:** scheduled, late, failed in the last day, waiting for approval.
   - **Pictures and spending:** money spent on pictures (all time), pictures made, % that used the backup provider.
   - **Background work:** jobs waiting, oldest waiting (minutes), failed.
   - **Errors in the last hour:** database and background errors.
   - **Version:** release number, build, and the last release check.
4. **"Updated: date time."** and a reminder that only counts, times and costs are shown.

### Tasks

**Refresh.** Press **Refresh**; the "Updated" time moves on (tested: 10:53:13 → 10:53:21). The page also refreshes whenever you open it.
**Act on a warning.** Read the yellow line. Failed background jobs and errors are looked at by your administrator or system provider (the page has no link to them).

### Common problems

- "The health check could not be loaded. Try Refresh in a minute."
- "Nothing to show yet." No data for this company.

### Good to know

- The amber **Background work** dot comes from failed jobs; the other six were green on the test site.
- Phone width: cards stack, the **Refresh** icon sits at the top.

![Phone](images/connect-and-settings/61-health-check-phone.png)

---

## 7. Data protection

**What this is for.** Data protection is where you handle privacy duties: check whether a person may be contacted, see what would be deleted for a person, and erase a person's data when they ask. Every erasure is kept in a log.

**When you would use it.**
- A customer writes "delete all my data" and the manager finds and erases that person.
- A sales rep checks a prospect before contacting them, to be sure they asked not to be contacted.
- An auditor asks for proof, and the manager shows the erasure log.

**In short.** Your own rules for contacting businesses you found (countries, reason, notices, how long to keep data) and tools to erase a person's data when they ask. The page says these are your rules, not legal advice: ask your lawyer to confirm them.
**Who uses it.** Admins and managers. Others see the boxes greyed out with "Only admins and managers can change these rules."

**How to open it.** Sales Agent menu → **Connect and settings** → **Data protection**.

### Screen tour

![Data protection top](images/connect-and-settings/70-data-protection-top.png)

1. **Your rules:**
   - **Countries you may contact (one per line)**, for example Bangladesh.
   - **Reason for contacting:** **Legitimate business interest** or **Only with their consent**.
   - **When the contact looks like a person, not a company:** **Allow**, **Warn me and ask for a check** or **Do not allow**.
   - **Do not allow contact outside these countries** (tick box).
   - **Remind me that the first message must say where we found their details and how to stop** (tick box).
   - **How long to keep a prospect (days) before their contact details are erased:** one box each for **Pending, Deferred, Rejected, Approved, Merged** (1 to 3650 days; 180, 180, 30, 730, 30 on the test site).
   - **First message notice (English)** and **(Bangla):** the wording that is added to the first message. `{offer}` and `{optout}` are filled in automatically.
   - **Save rules.**
2. **Erase a person's data:** **Prospect ID**, **Reason**, tick box **The business is a person: also remove the name, website and address**, **Type the prospect ID again to confirm**, and the red **Erase data**. It removes the contact details and keeps only a scrambled fingerprint so the person is not added again. **This cannot be undone.**
3. **Delete a person's data:** **Email**, **Phone**, **Prospect ID** (fill one or more), **Reason** (*The person asked us to delete their data*, *We kept the details by mistake*, *Other*), and **See what will be deleted**. It first shows only counts (prospects, campaign members, research notes), then asks you to type ERASE and press **Delete this person's data**. If the person is also in your CRM, it tells you to delete them there too.
4. **Check a prospect before contacting:** a **Prospect ID** box and **Check**. The answer is **OK to contact**, **Check before contacting** or **Do not contact**, with reasons.
5. **Erasure log:** table **When / Kept (scrambled) / Reason** of past erasures; shows "No erasures yet." when empty. The kept value is masked (for example a phone ending in 02, or z***@example.com).

### Tasks

**Change your rules (not pressed).** Edit the boxes → **Save rules** → message "Your rules are saved."

**See who would be deleted (tested, read-only).** Put an email in **Email** and press **See what will be deleted**. A person who is not in your company shows "Nothing found for this person." With all three boxes empty you see "Give an email address, a phone number or a prospect ID."

![Person lookup](images/connect-and-settings/72-data-protection-person-lookup.png)

**Erase one prospect (not pressed).** Fill the ID, reason and confirmation; **Erase data**; a question "Erase the data of …? This cannot be undone." With an empty ID you see "Enter the prospect ID." (tested).

![Needs an ID](images/connect-and-settings/71-data-protection-erase-needs-id.png)

**Check a prospect (tested).** Type a prospect ID and press **Check**. With an ID that does not exist the page shows a "Not found" box saying "Sales Prospect … not found". With the box empty you now see "Enter the prospect ID."

![Not found](images/connect-and-settings/73-data-protection-check-notfound.png)

**Read the erasure log.**

![Erasure log](images/connect-and-settings/74-data-protection-log.png)

### What happens next

Saved rules apply to the company straight away (the warnings on first messages, the "outside these countries" check). Erasing replaces details with a fingerprint and writes a line in the Erasure log. Erasing cannot be reversed.

### Good to know

- There is no data export on this page; only checking, deleting and erasing.
- The log date now follows your date format (it showed raw year-month-day with seconds fractions before the fix made during this test).
- **Phone width:** the form fits one column.

![Phone](images/connect-and-settings/75-data-protection-phone.png)

---

## Record types in this chapter

**Sales Agent Settings** is documented in section 3 (purpose, list, form, fields). The other records behind these pages (the Chrome extension connections, agent runs, the erasure log) are shown only through the pages above; they have no separate screens documented here.

## What was not tested

- Anything that saves, connects, disconnects, creates a connection, stops or retries a run, or erases data (rules in the task).
- Provider **Test** buttons (they call outside services with saved keys).
- Behaviour for a non-admin role (only a System Admin account was available).
- Installing the Chrome extension itself.
- The page while a run is active or has failed (none existed).
