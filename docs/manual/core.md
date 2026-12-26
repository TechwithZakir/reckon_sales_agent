# Chapter: Core pages

**What this chapter is about.** These five pages are where a sales team spends the day. **Home** shows what your AI
sales team is doing and what needs your decision. **Get started** sets the team up once. **Sales Analytics** shows
whether it is working. **Inbox** is where customers' messages are answered. **Meetings** keeps the calls and visits you
have booked. Read this chapter first: every other chapter builds on these pages.

Five pages you use every day: **Home** (the Agent Studio), **Get started**, **Sales Analytics**, **Inbox** and
**Meetings**. They sit at the top of the Sales Agent menu on the left. Screenshots were taken on the sandbox, with test
data, as a System Admin. Bugs found while testing are in [core-bugs.md](core-bugs.md).

> **Dry run.** On the sandbox the pill on Home says "Dry run: nothing is sent". Approved messages are recorded, not
> delivered. On your live site the pill says "Sending live".

## The side menu
The main pages are grouped: Conversations, Find customers, Campaign, Social Content Agent, Connect and settings, and **Advanced** (closed until you click it). If the Commerce Agent add-on is installed, its pages appear in a **Commerce Agent** group of their own.

Some plain lists are no longer in the menu, because a normal screen already shows the same records: Signup forms (list), Segments, Audiences, Campaigns (list), People in campaigns, Message activity, AI campaign advice, Research reports, Lead scores, Background tasks, Social posts, Usage and limits and Activity log. You reach them from their own screens (for example Signup forms and lists, Campaigns, Content Calendar, Costs and Usage) or by typing the name in the search box.

## The welcome tour (first visit)

**What this is for.** A one-minute walk through the main parts of the product, shown once, so a new person knows where
things are before they click anything.

**When you would use it.**
- A new salesperson opens the app on their first morning and wants to know what each button is for.
- A manager wants to show a new colleague around without booking a training session (press **Help**, then **Replay the
  welcome tour**).

The first time you open Home, Get started or Inbox in a browser, a short tour opens: six steps ("Welcome to your AI sales
team", "Get started", "Find customers", "Campaign", "Inbox and Meetings", "Need help?"). Press **Next** to move on, or
**Skip** or the **×** to close it. It does not come back in that browser. To see it again, press **Help** on Home and then
**Replay the welcome tour**.

![Welcome tour, step 1](images/core/00-tour-step1.png)

---

# 1. Home (Agent Studio)

**Route:** `sales-agent`. **Who uses it:** everyone on the sales team. Managers also see the buttons that start work.

## What this is for
Home is your day at a glance: what needs a decision from you, how many leads you have found and contacted, and what the
13 AI agents are doing right now. It is the first page to open each morning.

## When you would use it
- A sales rep opens Home at 9am to see which leads are waiting for approval and which calls to make today.
- A sales manager checks that the agents are working, that nothing is stuck, and how much of this month's limit is used.
- The owner wants a quick answer to "how many leads did we find, and how many replied?" without opening a report.

## How to open it
Left menu, **Sales Agent**, **Home**. You also arrive here from the **Open the Agent Studio** button on Get started.

## Screen tour

![Home](images/core/01-home.png)

1. **Top buttons:** **Find customers** (opens Find customers), **Review new leads**, **Analytics**, **Integrations**,
   **Open CRM** (leaves Desk for the CRM), and **Help** (a short guide in a window, with a list of words such as Lead, Fit,
   Segment, Pilot, Opt-out, and a link to replay the welcome tour).
2. **Your AI sales team** heading and status pills:
   - **Autopilot on / off**: whether the agents work by themselves.
   - **AI on** with the AI provider and model, or **AI off**.
   - **Dry run: nothing is sent**, **Sending live**, or a red **Kill switch on** (sending is stopped for everyone).
   - **Last run ... ago**: when the agents last ran.
   - **Finish setup (n%)**: only shown until Get started is complete; it opens Get started.
3. **Send me today's digest** emails you the day's summary (calls to make, what needs you). **Run agents now** (managers only)
   asks the agents to do a round of work immediately.
4. **Your pipeline at a glance:** eight bars, left to right: **Found**, **Researched**, **Qualified**, **Approved**,
   **In CRM**, **Contacted**, **Replied**, **Positive**. Taller bar = more leads at that stage. These are all-time totals.
5. **Autopilot settings** (managers, when autopilot is on; click to open): **Leads per week**, **Approved leads before a
   campaign**, **Auto-approve leads at fit score**, **Choose segments automatically**, **Give calls and follow-ups to
   (user)**, **Daily digest at 08:00**, **Also send the manager digest to**, **Let AI decide clear-cut leads**, then **Save**
   and **Turn autopilot off**. If autopilot is off, this area instead shows "Let the agents run on their own" with a tick
   box ("I agree the agents may use our enabled lead sources...") and **Turn on autopilot**. If the business profile is not
   started, you see **Start with your website** (a website box, an optional sentence, **Start**).
6. **Limits and capacity:** three columns of usage bars. *Lead capture* (leads this month, websites researched this month,
   discovery jobs at once), *AI* (provider and AI calls this month), *Sending* (messages today, in the last hour, this
   month, and a line that says whether sending is a dry run).
7. **See what each AI agent is doing** (13 agents). Tick **Conversations on autopilot** to let the agent answer routine
   messages by itself. Filter chips: **All**, **Needs you**, **Working**, **Idle** (each shows a count). **Cards** / **List**
   switches the layout. The search box, the sort box (**Needs you first**, **Agent A–Z**, **Most work done**) and the page size
   box work together. Every agent card shows its name, what it does, its state (**Needs you**, **Working**, **Idle**), what
   it did last, a few counts, **Details**, and a shortcut button to the page where its work lives (for example **Inbox →**).
8. **Needs you today:** the decisions waiting for you (see the tasks below). Search, sort and paging as above.
9. **Calls and follow-ups** (appears when there are calls to make) and **Live activity** (the latest work of every agent,
   with search, sort by newest, oldest, agent or action, and paging). A blue reference in a row opens that record.

Every section title has a small arrow: click it to fold the section. Home remembers what you left open or closed.
The page refreshes itself every 8 seconds, so your search words and page stay put.

No button floats over your pages. The number beside **Inbox** in the sidebar, and on the chat button in the tools at the
bottom right, is how many conversations are waiting for your reply. When you open a page with conversations waiting, or
a lead writes in, a short alert says so: click it to open the Inbox (`/desk/sales-agent/sales-inbox`). Muted chats are
not counted.

![Agent list view](images/core/06-home-agents-list.png)

## Step-by-step tasks

### See what one agent is doing
1. In **See what each AI agent is doing**, press **Details** on a card (or click the card, or focus it with the Tab key and
   press Enter).
2. A window opens with: what the agent does, **Right now**, its counts, **Waiting for you** (with **Show me**), **Latest
   work**, and **Go to** buttons for its pages.

![Research agent details](images/core/07-home-agent-details.png)

### Find what needs you
1. Press the **Needs you** chip to show only agents that are waiting for you (the count changes during the day), or press the amber **Needs
   you** tag on a card to jump to that agent's request in **Needs you today**.
2. Do the request in its card: for example **Open Conversations**, **Open Integrations**, review leads with **Approve** or
   **Reject**, or **Approve and launch the pilot** for a campaign.

### Review leads from Home
1. Under **Review leads**, read each lead's fit line: **Fit** (how well they match your ideal customer, 0–100), **Chance**
   (how likely they are to buy) and **Match** (how sure we are it is the right business).
2. Press **Approve** (adds the lead to the CRM) or **Reject** (sets it aside). **Open the full review** goes to Review new
   leads. If the AI has made suggestions, **Accept the AI's suggestions** asks you to confirm first.

### Approve a campaign
1. Under **Approve campaign: ...**, read the offer, the pilot size and each step's message (click a step to read it).
2. If a **content check** found problems, tick "I have read these and the campaign is accurate", or press **Edit** to
   fix the campaign first.
3. **Approve and launch the pilot** starts a small test. It is the only way a campaign starts; the agents never launch one
   alone.

### Get help
Press **Help** at the top. A window explains the page and the words used.

![Help window](images/core/09-home-help.png)

## What happens next
- **Run agents now** and **Do it** buttons queue background work. Follow it in **Live activity**.
- **Approve** on a lead adds it to the CRM. Approving a message sends it only when the Sending pill says **Sending live**
  and you are inside your daily limits. In a dry run it is recorded only.
- **Turn on autopilot** needs the tick box first; launching campaigns and sending messages still wait for you.

## Phone width (390 px)
The menu folds behind the three-bar icon, buttons wrap, and the pipeline becomes two rows of four. Nothing runs off the
side of the screen.

![Home on a phone](images/core/10-home-phone.png)

## Common problems
| What you see | What to do |
|---|---|
| "The AI could not review this lead. The AI service has no credit left." | Ask your administrator to add AI credit. Everything else keeps working. |
| "The AI service did not accept the key." (campaign content check) | Ask your administrator to check the key in Integrations. |
| "Type your website, or a sentence about what you sell." | The Start box was empty. |
| "Tick the box to confirm first." | Tick the consent box before **Turn on autopilot**. |
| "A manager can start this." / "Ask a Sales Agent admin or manager to start." | Your role cannot start agent work. Ask a manager. |
| "Confirm you have read the issues." | Tick the box under the content check before approving. |
| "Discovery failed ... No Brave Search API key is configured." in Live activity | Ask your administrator to add the lead search key. |

## Good to know
- Managers and admins see **Run agents now** and the autopilot settings; other roles see Home without them.
- Salespeople see "Only my calls and follow-ups" ticked; managers see the whole team.
- Cost and limits shown in **Limits and capacity** come from your plan. Costs of AI calls count against **AI calls this month**.
- Not pressed during testing (they send, spend or change shared settings): **Send me today's digest**, **Run agents now**,
  **Approve / Reject**, **Approve and launch the pilot**, **Save** and **Turn autopilot off**, the autopilot switch. See
  [core-bugs.md](core-bugs.md).

---

# 2. Get started

**Route:** `sales-setup`. **Who uses it:** a manager or admin setting up the company once; a new salesperson sees a shorter
version.

## What this is for
A guided checklist of six steps that sets up your AI sales team. AI fills in most of it; you check it and correct anything
wrong. Every step can be changed later. It exists so that a business can start without learning every setting first.

## When you would use it
- A business owner starts using the product for the first time and wants the AI to learn what the company sells.
- A manager changes the business address, the people who make calls, or the customer segments after the company
  changes direction.
- A new salesperson joins and sees a short version that only asks for their name and phone number.

## How to open it
Left menu, **Sales Agent**, **Get started**. Home also shows **Finish setup (n%)** until you are done.

## Screen tour

![Get started](images/core/02-get-started.png)

1. **Set up your AI sales team** and a round **progress** badge (100% when all six steps are done). A salesperson sees
   "Welcome to the sales team" with two steps (**You** and **Your day**) instead.
2. The green line **All set.** with **Open the Agent Studio** appears when every step is done.
3. The six steps, each with a number (or a tick), a one-line reason and a state tag **Done** or **To do**. Click a step's
   heading to open or close it. The first step still to do opens by itself.
4. **Agent Studio** (top right) goes to Home.

## The six steps

| Step | What you do |
|---|---|
| **Your business** | Type your website and press **Read my website**: the AI fills in the fields. Check them: **Business name**, **What you sell (one sentence)** (required), **Products and services**, **Industries you sell to**, **Types of business that buy**, **Where you sell**, **Competitors (never contacted)**. Press **Save and continue**. |
| **Your market** | Press **Start research** (about two minutes). The agent proposes customer segments, each with a priority. The priority 1 and 2 segments are ticked. Untick what you do not want, then **Target these segments** (at least one). Without AI, a plan is built from your business profile instead. |
| **Sales facts** | **Draft facts** (or **Draft more**) writes short facts from your website. Untick anything untrue, then **Approve ticked facts**. Messages may only use approved facts. **Edit** opens a fact. |
| **Your team** | **Emails are signed by**, **Your business address** (required, shown at the bottom of every email), **Who makes the calls**, **Also send the daily digest to**. A "Use ..." link fills a suggestion. **Save and continue**. |
| **Lead sources** | Shows which sources your provider has switched on (business listings, web pages with contact details, web search). Tick the consent box and press **Use Smart Sources**. |
| **Autopilot** | Set **Leads to find per week**, **Approve leads automatically at fit score**, **Approved leads before a pilot campaign is drafted**, tick **Let AI decide clear-cut leads** and **Daily digest at 08:00**, tick the consent box, then **Turn on autopilot**. When it is on, **Tune it in the Agent Studio** goes to Home. |

![Your business step](images/core/11-setup-business.png)
![Your market step](images/core/14-setup-market.png)
![Sales facts step](images/core/15-setup-facts.png)
![Lead sources step](images/core/13-setup-sources.png)

## Salesperson version
Two steps: **You** (first name said on calls, last name, mobile number; **Save and continue**) and **Your day** (how a day
works: a digest at 08:00, tap the number to call, pick an outcome, the agents do the rest; **See my calls** and **Got
it**). Not tested: only an admin account was available.

## What happens next
Each save moves you to the next step that is still to do. The page watches by itself while the AI reads your website or
researches your market. When the last step is done, the round badge shows 100%.

## Common problems
| Message | What to do |
|---|---|
| "Type your website first." | Enter the address before **Read my website**. |
| "The website could not be read. Fill in the fields below instead." | Type the details yourself. |
| "Say what you sell in one sentence." | Fill **What you sell**. |
| "Describe your business first (step 1)." | Finish step 1 before step 2. |
| "Keep at least one segment." / "Tick at least one fact." | Tick something first. |
| "Emails need a sender name and your business address." | Fill both fields. |
| "Tick the box to confirm first." | Tick the consent box. |

## Good to know
- Nothing is sent by finishing setup. Launching campaigns and sending messages always wait for a person.
- On the sandbox all six steps were already done, so saving buttons were not pressed (they change the shared business
  profile). The "Your team" step was not captured because it shows staff names.

![Get started on a phone](images/core/16-setup-phone.png)

---

# 3. Sales Analytics

**Route:** `sales-analytics`. **Who uses it:** managers and owners.

## What this is for
Shows how leads move from discovery to revenue, which channels, segments and sources work, and what the agents did. It
turns the day-to-day activity into numbers a manager can compare week by week.

## When you would use it
- A sales manager prepares the weekly meeting and wants to know how many leads were found, contacted and replied.
- The owner is deciding whether to keep paying for a lead source and checks which one produces qualified leads.
- A marketer compares two campaigns to see which message got more positive replies.

## How to open it
Left menu, **Sales Agent**, **Sales Analytics** (also **Analytics** on Home).

## Screen tour

![Sales Analytics](images/core/03-analytics.png)

1. Two tabs: **Overview** and **Source Analytics**.
2. **Period buttons:** **7 days**, **30 days** (default), **90 days**, **180 days**. The text under the heading says
   "Last 30 days, compared with the 30 days before."
3. **Campaign filter:** **All campaigns**, each campaign by name, or **Conversations** (leads from chats).
4. **Eight tiles:** **Leads found**, **Qualified**, **Added to CRM**, **Outreach (messages and answered calls)**, **Reply
   rate**, **Positive replies**, **Deals**, **Won value**. Each compares with the period before ("No earlier data" if there
   was none).
5. **Daily activity:** a line chart of leads found, contacted, replies and positive replies. **Show as a table** under it
   gives the same numbers as rows.
6. **Pipeline:** Found, Approved, In CRM, Contacted, Replied, Positive, Deals, Won, with the percentage that moved on from
   the step before.
7. **Agent work:** bars per day for the agent groups (Research & data, Content & social, Governance, Engagement &
   conversations), also with **Show as a table**.
8. **Calls and AI triage:** calls assigned, outcomes logged, how many were reached, interested, a count for each call
   outcome, and the AI's verdicts on borderline leads (**Looks like a fit**, **Misfit**, **Unsure**).
9. **Channels** (WhatsApp, website chat ...): messages in, answered, median time to answer, new leads, deals.
10. **Segments**, **Lead sources** and **Campaigns** tables: leads, contacted, replied, positive, deals, won value.
    Click a column title to sort, use the search box and the page size box.

![Table view](images/core/17-analytics-table.png)

## Source Analytics tab

**What this is for.** It shows where your leads come from and what each source costs, so you can keep the sources that
work and drop the ones that do not.

**When you would use it.** A manager sees many duplicate leads from one source and wants to know if it is worth keeping.
Or the owner asks "what does one qualified lead cost us?"

![Source Analytics](images/core/18-analytics-source.png)

Choose **By source** or **By campaign** and a period. Tiles: **Leads found**, **Duplicates skipped**, **Have a way to
contact**, **Qualified**, **Deals won**, **Cost per lead**, **Cost per qualified lead**. Tables: **Sources** (searches, leads,
duplicates, can be contacted, qualified, approved, deals won, cost) and **Which source is worth keeping**. A yellow line
says how many searches failed and can be retried. Costs show a dash, never zero, when no price per search is set.

## Step-by-step tasks
1. **Compare periods:** press 7, 30, 90 or 180 days. All tiles and charts follow.
2. **Look at one campaign:** pick it in the campaign box. A campaign with no sent messages shows zeros.
3. **Read a chart as numbers:** press **Show as a table**.
4. **Find the best source:** open **Source Analytics**, sort **Which source is worth keeping** by **Approval rate**.

## Common problems
| What you see | Meaning |
|---|---|
| "No earlier data" | There was nothing in the previous period to compare with. |
| "Costs are not shown because no price per search is set." | Ask your Reckon administrator to set the price per search. |
| "1 searches failed and can be retried below." | A lead search failed (for example a missing key). Retry it from Find customers. |
| Replied is 0 here but 20 on Home | Home counts all leads that wrote in, all time; Analytics counts replies to outreach in the chosen period. See bug C-5. |

## Good to know
Read only: nothing on this page sends or changes anything. It works at phone width (390 px) with tiles stacked.

![Analytics on a phone](images/core/19-analytics-phone.png)

---

# 4. Inbox (Conversations)

**Route:** `sales-inbox`. **Who uses it:** whoever answers customers. Managers also see **Settings** and **Chat and channels**.

## What this is for
One desk for customer conversations from website chat, WhatsApp and other channels, with a suggested answer ready for you to
approve. The page title is **Conversations**. Nobody has to check several apps: every customer message arrives here.

## When you would use it
- A customer writes on the website chat at night. In the morning a sales rep opens the Inbox, reads the suggested answer
  and sends it.
- A manager looks at **Waiting for a reply** to make sure no customer has been left without an answer.
- A rep hands a conversation to a colleague who knows the product better, or marks it resolved when the deal is settled.

## How to open it
Left menu, **Sales Agent**, **Inbox**. Also **Open Conversations** on Home.

## Screen tour

![Inbox](images/core/04-inbox.png)

1. **Top buttons:** **Reports**, **Settings** and **Chat and channels** (managers), **Help**.
2. **Left menu:** your company name and a search box; the pencil button starts a new conversation. **My conversations**;
   **Conversations** (**All conversations**, **Mentions**, **Taking part**, **Waiting for a reply**); **Folders** (saved
   filters, "Save as folder"); **Teams**; **Labels** (for example needs-human); **Channels** (each chat and WhatsApp number).
   At the bottom: your name and an Online/Offline status.
3. **List:** the title with a status box (**Open**, **All statuses**, **Pending**, **Snoozed**, **Resolved**), a filter button,
   a sort button, tabs **Mine**, **Not assigned**, **All** with counts.
4. **Conversation:** the messages and reply box appear here when you pick a conversation. A green **Live** tag shows that
   the list updates by itself.
5. **Details:** the customer's details on the right.
6. On a phone the three panels become **Conversations** and **Customer details** tabs along the bottom, with the left menu
   behind the small button.

![Status box](images/core/22-inbox-status.png)

## Step-by-step tasks
1. **See what waits for you:** press **Waiting for a reply**.
2. **Find one customer:** type in **Search conversations**.
3. **Filter:** the funnel button, then **Save as folder** to keep the filter in the left menu.
4. **Answer:** pick a conversation, read the suggested reply, edit and send. Not tested (see below).

## Common problems
| What you see | What to do |
|---|---|
| "Nothing is assigned to you right now." | The Mine tab is empty. Try **Not assigned** or **All**. |
| "0 conversations shown" / "No conversations here." | No conversation matches. On the sandbox this showed even though Home reports 14 waiting (bug C-2; fixed in `1ef4a87`: leads that only had chat messages now get a conversation when the update runs, so the Inbox lists them). |
| "One of the filters is not available." with **Try again** | Seen on **Mentions** (bug C-3). |

## Good to know
- Replying sends a real message; replies are not sent in a dry run. Answers drafted by the agent wait for a person unless
  **Conversations on autopilot** is on (Home).
- Not tested: opening a conversation, replying, assigning, labels, macros, saving a folder (no conversation exists in the list,
  and replying would send). Details of the conversation screens belong to the Conversations chapter.

![Inbox on a phone](images/core/28-inbox-phone.png)

---

# 5. Meetings

**Route:** `sales-meetings`. **Who uses it:** salespeople and managers.

## What this is for
Shows meetings that are coming, interested leads that still need a time, and meetings that ended and need an outcome. You
can also book one by hand. It makes sure an interested lead is never forgotten and every meeting ends with a note.

## When you would use it
- A lead says "yes, let's talk" and a sales rep books a video call in two clicks.
- A rep opens **Agenda** in the morning to see today's meetings and the links to join.
- After a meeting a rep records whether it happened (Held, No-show or Cancelled), so the manager can see the real result.

## How to open it
Left menu, **Sales Agent**, **Meetings**.

## Screen tour

![Meetings](images/core/05-meetings.png)

1. **Top buttons:** **Agent Studio**, **Conversations**, **Help**, and the blue **New meeting**.
2. **Five tiles:** **Today** (still to come), **Next 7 days** (booked), **To book** (interested leads), **Needs an outcome**
   (meetings that ended), **Held, 30 days** (with the percentage that did not happen). Click a tile to jump to its view.
3. **Tabs:** **Agenda**, **Week**, **All meetings**.
4. **Search** by lead, phone, email or note, and the **Everyone / Only mine** (or one person) box. They narrow every view.
5. **Agenda** has up to three groups: **To book** ("the lead is interested; pick the time they chose, or another"), **What
   happened?** (meetings that ended) and **Coming up** (booked meetings by day). Each card has the time, lead, how (video,
   phone, in person), a **Join** link, and **Details**.
6. **Week** shows seven days with arrows ‹ **This week** ›.
7. **All meetings** is a table: When, Lead, Status, Mode, Owner, Notes, with sorting and pages.

![Week view](images/core/23-meetings-week.png)
![All meetings](images/core/24-meetings-all.png)

## Step-by-step tasks

### Book a meeting by hand
1. Press **New meeting**.
2. Choose the **Lead**. Choose **Starts on**, then **How** (Video call, Phone, In person), **Link or place** and **Note**.
3. Press **Save**. The meeting appears in the calendar and a CRM task is created.

![New meeting](images/core/25-meetings-new.png)

If you leave the Lead or Starts on empty, a red message appears under the field: "Choose the lead this meeting is with." and
"Choose when the meeting starts."

![New meeting, missing answers](images/core/26-meetings-new-error.png)

### Let the agent propose times
Tick **Let the agent propose three times and draft the invitation**. The time fields disappear. Press **Save**: three times
are proposed and the invitation waits for your approval.

![Agent proposes times](images/core/29-meetings-new-agent.png)

### Book an interested lead
In **To book**, press the time the lead chose (or **Other time**). The meeting is booked with a CRM task.

### Record what happened
In **What happened?**, press **Held**, **No-show** or **Cancelled** and write a note. A no-show gets new times proposed for
your approval.

### Reschedule or cancel
On a booked meeting press **Reschedule**, or **Cancel** (asks you to confirm; it leaves the calendar). **Details** also gives
**Save note**, calendar links (Google Calendar, Office 365, Outlook.com, Download .ics) and the history of the meeting.

## What happens next
Booking creates a calendar event and a CRM task, and reminders go a day and an hour before. If your Google Calendar is
connected in Desk, new meetings are added to it.

## Common problems
| What you see | What to do |
|---|---|
| "Nothing booked. Press New meeting, or wait for interested leads to appear above." | Normal when there are no meetings. |
| "No meetings match." | Clear the search or choose Everyone. |
| "This lead already has an open meeting" | That lead already has one; open it from the list. |
| "Calendar links are not available for this meeting." | The meeting has no time yet. |

## Good to know
- Nothing is sent to the lead until you approve the invitation.
- The screenshots show three sample meetings (MAN-core test leads with example.com emails), booked by hand with **New meeting**.
  Tested: **New meeting** with **Save**, the Agenda, Week and All meetings views, and the **Details** window with its calendar
  links. Not tested: **Reschedule**, **Cancel**, the outcome buttons (**Held**, **No-show**, **Cancelled**), **To book** and
  **Let the agent propose three times**, because they change or cancel a booking or call the AI.
- The page works at phone width (390 px): tiles in two columns, **New meeting** becomes the blue plus button.

![Meetings on a phone](images/core/27-meetings-phone.png)

The **Details** window of a booked meeting:

![Meeting details](images/core/30-meetings-details.png)
