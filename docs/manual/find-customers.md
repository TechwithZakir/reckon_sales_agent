# Chapter: Find customers

**In short.** Find customers is where new business starts. You describe the kind of company you want to sell to, and the agent searches the web and your own lists for matches. It then scores each match, so you spend your time on the best ones. You check the matches, keep the good ones as leads, and see on a map where you still have too few. Nothing is sent to anyone from these screens.

This chapter covers the four screens in the **Find customers** group of the Sales Agent menu, and the record behind them:

| Menu label | What it is |
|---|---|
| Find customers | The guided page where you tell the agent who to look for and start a search |
| Review new leads | Where you check what the agent found, and approve, reject or put aside |
| All leads and contacts | The full list of everything found (the *Sales Prospect* record) |
| Coverage map | A table and a map that show where you have prospects and where you are thin |

Tested on the sandbox `erpdev.reckon.tech` on 20 December 2026, signed in as the System Admin. All records made during testing start with `MAN-find-customers`, including sample leads so the lists are not empty. Nothing was sent, published or approved.

> **About the sandbox.** At test time the Brave search sources showed **Ready** and the AI showed "AI assist on" with the Anthropic key set, but later the usage panel started saying "AI is paused. The AI key is not valid." Both states are described below. Where this chapter says "on the sandbox", it means what was on screen that day.

---

## 1. Find customers

### What this is for
This is where you tell the agent who your best customers look like (for example, pharmacies in Chattogram) and where to look for them. It saves you from searching the web by hand and copying names into a sheet.

### When you would use it
- A sales manager starts the month and wants 50 new pharmacy leads in Chattogram.
- A new owner sets up the agent for the first time and describes the business so the agent can suggest who to target.
- A team wants the same search to run every week without anyone remembering to start it.
- Someone has a list of businesses in a file and wants to bring it in.

### Details
A five-step page that takes you from "this is my business" to "the agent is searching". Use it once to set up, then again whenever you want a new search. **Who uses it:** a Sales Agent Admin or Manager can change and start things; a Sales Agent User can look but is told to ask an admin to set up a source.

### How to open it
Menu **Find customers → Find customers**.

### Screen tour

![Find customers, Source step](images/find-customers/01-find-customers-source.png)

1. **Top buttons**: *Review new leads* (goes to the review page), *Sales Analytics*, *Help* (a short guide for this page).
2. **Status pills** under the title:
   - *Background worker online* (green) means searches can run. *No background worker for jobs* (red) means a job would just wait; ask your administrator.
   - *53 of 1000 leads this month* is how much of your monthly lead allowance is used.
   - *AI assist on* appears only when the AI is switched on and has a working key. Otherwise you see *AI needs a key* or *AI key not accepted* (current main version).
3. **The five steps**: Your business, Source, Who to find, Campaign & schedule, Launch. A tick means done. You can click any step at any time; what is missing is shown on the step itself. On a phone only the numbers show.
4. **Limits and capacity** (click the title to fold it): leads this month, websites researched, discovery jobs at once, the AI model and AI calls this month. A red line "AI is paused. …" means the AI key was refused.
5. **Your discovery campaigns** (bottom): earlier searches with their status (*Planned*, *Completed*), schedule, number of leads, and a **Progress** button.

![AI paused message](images/find-customers/23-find-customers-ai-paused.png)

### Step 1: Your business
![Your business](images/find-customers/04-your-business.png)

Fields (all optional; chips are added by typing a word and pressing Enter, removed with ×):

| Field | What to enter | Example |
|---|---|---|
| Business name | Your company | Reckon Technologies Ltd. |
| What you sell | One line | Distribution management software |
| Products and services | Chips | DMS, van sales app |
| Problems you solve | Chips | stock-outs, slow collections |
| Target industries | Chips | Pharmaceutical, FMCG |
| Business types you sell to | Chips | distributors, wholesalers |
| Buyer roles | Chips | owner, procurement manager |
| Regions you serve | Chips | Dhaka, Chattogram |
| Signs of a good customer | Chips | several branches |
| Competitors (never leads) | Company names that must never become leads | |
| Your best customers | One per line: `Name | website | industry`. The agent looks for businesses like these | |

Buttons: **Import from won CRM deals** (fills the best-customers box), **Save**, **Skip, I know who to target** (jumps to Source), **Research my market** (the agent reads the web and proposes segments; shows *Researching your market...* for one to two minutes, then **Your market brief** with a checkbox per segment and **Use these segments**; the brief says whether it used AI or was "Built from your profile"). People without manager rights see the fields greyed out.

*Not pressed:* Research my market, Save, Import from won CRM deals, Use these segments (they use the AI allowance or change the company profile).

### Step 2: Source ("Where should the agent look?")
Pick a card. **Smart Sources** (recommended) searches every active source for your company at once and, once picked, lists which ones. **CSV Import** is for your own list. **Show all lead sources (advanced)** reveals the rest, grouped as Google Maps, Web search, Google search, Web. Each card has a badge: *Ready*, *Not enabled* (your provider has not switched it on), *Needs a search key*, or *Experimental*.

![All sources](images/find-customers/03-source-all-advanced.png)

If a source is not ready, a panel **Set up …** appears with a tick-box *I confirm we may use this source* and **Enable source** (not pressed). **Continue** stays greyed until a source is ready, with the words "Choose and set up a source first, then press Continue."

![Smart Sources selected](images/find-customers/02-source-smart-selected.png)

### Step 3: Who to find
![Who to find, empty](images/find-customers/05-who-to-find-empty.png)

| Field | What it does |
|---|---|
| Saved profile | Pick an earlier profile to edit, or *New profile* |
| Profile name | Your own name for this audience (required in practice; the search is named after it) |
| Market | B2B, B2B2C or B2G |
| Search keywords | Words to search, English or Bangla |
| Buyer types, Industries, Needs your offer solves | Extra chips that help scoring |
| Locations | Places, filled by the pickers below or typed as `Area, City` |
| Exclude businesses mentioning | Skip businesses that contain these words |
| Country to search in | Phone checks follow the country |
| Add a place | Division, then District, then Area (Bangladesh), or a city for other countries, then **Add** |
| Business types | Tap a type to add its English and Bangla words to Search keywords; tap again to remove |

**Suggest with AI** (only when AI is on) adds keywords and Bangla variants. **Back** and **Save & continue** at the bottom. Saving creates or updates a *targeting profile*.

![Who to find, filled](images/find-customers/06-who-to-find-filled.png)

### Step 4: Campaign & schedule
![Campaign and schedule](images/find-customers/07-campaign-schedule.png)

- **Campaign name** (starts as the profile name).
- **Leads to find per run** slider, in steps of 5, up to the plan limit (100 on the sandbox).
- **When**: *Run now*, *Now + repeat*, *Schedule only*. The last two show **Repeat** (Daily, Weekly, Monthly) and a time (server time).
- **Research websites automatically** (find emails, social profiles, buying signals, score each lead) and **Widen searches with AI** (greyed out when AI is not available).
- **Preview searches** lists the exact searches that would run and the maximum results each. This costs nothing.

![Preview searches](images/find-customers/08-campaign-preview-searches.png)

### Step 5: Launch
![Review and launch](images/find-customers/09-review-and-launch.png)

A summary of source, targeting, campaign, leads per run, timing and research. If something is missing the page says "Before you can start, finish: …" with links, and **Start discovery** is greyed. With *Schedule only* the button reads **Save schedule**.

*Not pressed:* **Start discovery** (it spends search and AI allowance on real providers).

### Tasks
**Start a search with Smart Sources (about 3 minutes)**
1. Open **Find customers**. Step 2 is shown if a market brief is already approved, otherwise step 1.
2. Click **Smart Sources**. Check it says *Ready*.
3. Click **Continue**. On *Who to find* give the profile a name, add a few keywords or tap a business type, add a place with **Add**.
4. Click **Save & continue**.
5. Choose how many leads and when. Click **Preview searches** to see what will run.
6. Click **Review & launch**, then **Start discovery**.

**What happens next.** A background job runs the searches one by one. The page switches to *Discovery in progress* showing searches done, new leads, duplicates skipped and researched. New leads appear under **Review new leads**. A job that stays *Queued* with a red note means no background worker is running. Scheduled campaigns run by themselves at the chosen time and appear in *Your discovery campaigns*.

### Common problems
| You see | What to do |
|---|---|
| "AI is paused. The AI key is not valid. Ask your administrator to update it." | An administrator must fix the AI key in **Integrations**. Searching still works; AI suggestions do not. |
| *AI needs a key* / *Needs a search key* on a source | The key for that provider is not set. Ask an administrator. |
| *Not enabled* on a source card | The provider has not switched it on for your company. |
| "No lead source is switched on yet." under Smart Sources | Same: ask your system provider. |
| "Ask a Sales Agent admin or manager to set up this source." | You do not have manager rights. |
| *No background worker for jobs* | Ask your administrator to start the workers. |
| "Add keywords or segments in the previous step." (Preview) | The profile has nothing to search for. |
| "We could not load the places right now." | Press **Try again**. |

### Good to know
- Nothing is searched until you press **Start discovery**; **Preview searches** is free.
- Allowances shown at the top (leads, websites, AI calls) are monthly limits for your company.
- Each section folds when you click its heading and remembers that on your computer.
- Tested on the sandbox at 390 px width: the page fits with no sideways scrolling.

---

## 2. Review new leads

### What this is for
The agent finds many businesses, but not all are a good fit. This page is your checkpoint: you look at each one, with its score and where it came from, and decide what happens to it. Only leads you approve move on to the CRM.

### When you would use it
- A sales rep opens it each morning, approves the best leads and rejects the ones that are plainly wrong.
- A manager spots two entries that look like the same business and compares them before anything is merged.
- A rep is unsure about a lead and puts it aside to look at later.
- A manager picks ten approved leads and adds them to a campaign in one go.

### Details
You check each lead the agent found and decide: approve, reject or put aside. An approved lead is copied to the CRM. **Who uses it:** sales managers and sales people; approving, rejecting, assigning and adding to a campaign or list need a manager or admin role (a plain User only sees *Put aside*, *Research again* and *Add tag*).

### How to open it
Menu **Find customers → Review new leads**, or the button on *Find customers*, or by clicking a number on the Coverage map.

### Screen tour
![Review new leads](images/find-customers/10-review-new-leads.png)
(Phone and email column hidden in this picture on purpose.)

1. **What we tell people when we contact them** (fold-out): your contact rules in plain words, with a reminder they are not legal advice.
2. **Tabs** with live counts: *To review*, *Put aside*, *Approved*, *Rejected*, *All*, *Approved but not in the CRM*, *Skipped records*. The counts follow the filters below.
3. **Filters**: Search by name (press Enter or click out of the box to apply), Result (Qualified, Needs review, Not qualified, Not scored), Where it came from, City, Industry, Campaign, Has an email, Has a phone, Email check, Phone check, Possible duplicate, Fit from / up to, Identity at least %, Sort (Best chance first, Newest, Oldest, Highest fit, Strongest buying signal, Most evidence, Surest identity, Name A to Z, City A to Z). **Clear filters** resets all.
4. **Saved views**: *Choose a view*, *Save this view*, *Delete view* keep a favourite filter set.
5. **The table** (one row per lead; tick the box to select, up to 200):
   - *Business*: name, a yellow *Possible duplicate of PROS-… Compare* note when it looks like another record, industry, city, where it came from, and how sure the agent is that it is one real business ("Identity 60% · 1 source").
   - *Website*, with **Where this came from**.
   - *Result* and *Deal probability* (with **Why this score**).
   - *Fit*, *Buying signal*, *Evidence* (0 to 100 each).
   - *Contact* (Contactable or No Contact Channel), *Phone and email check* (for example Mobile, Role address, Free mailbox), *Research* (a link to the evidence report).
6. **Pages** at the bottom: Previous / Next and "1–41 of 41".

### Tasks
**Understand a score.** Click **Why this score**: a window shows the Result, the sub-scores (industry match, size, signs of a need, quality of the evidence), "Why it scored this way", "What we do not know yet", and a link **Open the evidence**.

![Why this score](images/find-customers/13-why-this-score.png)

**See where the details came from.** Click **Where this came from**: each value (website, phone, email, address, name, city, industry) with its source and how sure (the sandbox leads all show "Not recorded" for how sure). Details from some sources carry "(limited keeping time)": they may only be kept for a short time until the website confirms them.

![Where this came from](images/find-customers/14-where-this-came-from.png)

**Compare a possible duplicate.** Click **Compare**. Two columns show the two records; matching cells are green. Buttons: **Preview the merge into the match** / **into this one**. A preview says what will be filled in and moved and "Nothing is deleted. You can undo the last merge." Only then does a **Merge** button appear. *Not pressed* (merge previews and Merge).

![Compare duplicates](images/find-customers/15-possible-duplicate-compare.png)

**Act on several leads.** Tick rows. A bar shows "2 selected" with **Approve, Put aside, Reject, Research again, Add tag, Assign owner, Add to campaign, Add to list, Clear selection**.

![Selection bar](images/find-customers/16-selection-toolbar.png)

- **Add tag** asks for tags separated by commas; leaving it empty says "Please fill in: Tags (separate with commas)".
- **Approve** first asks "Approve 2 prospects? Approved leads are copied to the CRM." with **No** / **Yes**. **Reject** and **Put aside** also ask first. **Research again** warns it uses your research allowance.
- **Add to campaign** lists only draft campaigns; **Add to list** lists your lists of specific people; **Assign owner** lists the users of your company. If there is none, a message says what to make first.
- After a bulk action a **Result** window shows how many were done and which were not, with the reason for each.

![Approve confirmation](images/find-customers/18-approve-confirm.png)

*Not pressed:* Yes on Approve, Reject and Put aside, Research again, Assign owner, Add to campaign, Add to list, Save this view, Delete view, Merge.

**Look at approved leads that are not in the CRM yet.** Open the tab *Approved but not in the CRM*: a table with the reason ("Approved, but the CRM copy has not been made yet. Try again.") and a **Try the CRM sync again** button (not pressed). Web chat and WhatsApp contacts appear here until their CRM copy exists.

![Approved but not in the CRM](images/find-customers/20-review-tab-not-in-crm.png)

**Put aside.** A lead you put aside leaves *To review* and waits in the *Put aside* tab, with a count. Here one sample lead was put aside for later.

![Put aside tab](images/find-customers/24-review-tab-put-aside.png)

**Skipped records.** Explains that records a search skipped (outside your market or matched an excluded word) are not kept unless the skipped-records log is turned on in settings.

### What happens next
Approving copies the lead to the CRM (a *CRM Lead*); if the copy fails, it shows under *Approved but not in the CRM*. Rejected and put-aside leads stay in their tabs. Nothing is sent to the lead from this page.

### Common problems
| You see | Meaning |
|---|---|
| "No prospects match these filters. Clear the filters to see everyone." | Your filters hide everything; press **Clear filters**. |
| "Nothing to review" | The *To review* tab is empty. |
| "You can select up to 200 at a time." | Too many ticked. |
| "Please fill in: …" | A required box in a pop-up is empty. |
| "There is no draft campaign to add people to." | Make a campaign first (see the Campaigns chapter). |
| "{n} not done" in a Result window | Open the list to see why each failed. |

### Good to know
- On the sandbox, counts shown were 41 to review, 17 approved, 2 rejected.
- Approval is a permission step: only managers and admins can approve, reject or assign.
- On a 1440 px screen the table runs to the right edge; scroll sideways to see *Research*.
- On a phone (390 px) the filters stack in two columns and the page fits the screen; the long table is meant for a larger screen.

---

## 3. All leads and contacts (the Sales Prospect record)

### What this is for
This is the complete address book of everything the agent or your team has saved, including leads you have already handled. Each record is one business or person with its score, history and notes.

### When you would use it
- A rep wants to find one business they heard about and see everything known about it.
- A manager checks why a lead got a low score, or what happened to it in a past campaign.
- A rep meets a customer at an event and adds them by hand.

### Details
The full list of every business or person the agent (or you) saved, with fit scores. **Most people work from Review new leads instead.** Open this list to find one record, check its history or add a lead by hand.

### How to open it
Menu **Find customers → All leads and contacts**. Direct address: `/desk/sales-agent/sales-prospect`.

### The list
![All leads and contacts](images/find-customers/30-prospect-list.png)

- Filter boxes: ID, Company, Business Name, **Review Status** (Pending, Approved, Rejected, Deferred, Merged), **Qualification Status** (Qualified, Not Qualified, Needs Review), City, Discovery Campaign, plus **Filter**, sort and the usual list menu.
- Columns: Business Name, Review Status, Qualification Status, Fit Score, Identity Confidence (bar), Deal Probability (bar), last updated, comments, like.
- "20 OF 62" shows the count; choose 20, 100, 500 or 2500 per page at the bottom.
- **Add Sales Prospect** (top right) opens a blank form.

### How records are made
Mostly by the app: a search, the Chrome extension, a website chat, WhatsApp or a signup form creates them. You can also add one by hand. Records made by the app show where they came from in *Source & Provenance*.

### The form
![New Sales Prospect](images/find-customers/31-prospect-new-form.png)

Saved example (test record `MAN-find-customers Test Traders`):

![Saved Sales Prospect](images/find-customers/33-prospect-saved-form.png)

**Fields you can fill in**

| Field | What to enter | Required |
|---|---|---|
| Company | Your company (filled in for you, "Reckon Technologies Ltd." on the sandbox) | Yes |
| Business Name | The business or person | **Yes** |
| Contact person | Who to address; used for `{{first_name}}` and `{{contact_name}}` in messages | No |
| Industry | Free text | No |
| Website | A web address, for example `https://example.com`. A Domain is filled in for you from it | No |
| Public Business Email / Phone | Public contact details of the business | No |
| Address, City, Country | Location (Country starts as Bangladesh) | No |
| Discovery Campaign | The campaign it belongs to | No |
| Lead owner | The salesperson who owns it | No |
| Do Not Contact | Tick to stop all messages | No |
| Review Notes | Free text | No |
| SMS Consent, WhatsApp Opt-in, Consent Source, Consent Date | Record how consent was given | No |
| Tags | Comma separated; segments and automations read them | No |

**Fields the app fills in (read only):** Review Status (starts *Pending*), Qualification Status, Fit Score, Maps Rating and Reviews, Identity Confidence ("How sure the agent is that this is one real business"), Website Confirmed by Web Search, Found By Sources, the AI Triage section (AI verdict, reasoning), Research Status, Buying Signal Score, Evidence Confidence, AI Fit Score, Deal Probability, Auto Approved, Contactability, CRM Organization and CRM Lead, Email check and its note, signup details, and the Source & Provenance section (campaign, connector, source type, reference, how and when it was saved, restricted-fields expiry, possible duplicate, merged into).

**Statuses**
| Review Status | Meaning |
|---|---|
| Pending | Waiting for a person to review |
| Approved | Accepted; a CRM lead is made |
| Rejected | Not a fit |
| Deferred | Put aside for later |
| Merged | Combined into another record |

| Qualification Status | Meaning |
|---|---|
| Qualified | Scored as a good fit |
| Needs Review | Scored in the middle; a person should look |
| Not Qualified | Scored as a poor fit |
| (empty) | Not scored yet |

**Buttons on the form**
- **Review ▾**: *Approve* (hidden once approved), *Defer*, *Reject*, *Merge Into…* (pick the record to keep).
- **CRM copilot**: a short summary and a suggested next step. On a new lead: "This lead is not in CRM yet. Next step: Add a follow-up task with a due date."
- **CRM ▾**: *Campaign history* (temperature, score, counts sent, opened, clicked, replied; "This person has not been in a campaign yet."), *Propose CRM change* (stage, deal value, probability, close date, reassign, task or note; goes for approval, "Sent for approval").
- **Research Website** (only when there is a website; queues a research job), **Score Again**.
- **Create CRM Lead** (blue; only when Approved and not yet in the CRM) and **Open in CRM** (when a CRM lead exists).
- Yellow and orange banners at the top warn about "limited keeping time" details and about a possible duplicate.

![Review menu](images/find-customers/34-menu-Review.png)
![Campaign history](images/find-customers/36-campaign-history.png)
![Propose CRM change](images/find-customers/37-propose-crm-change.png)

**Checks done when saving**
- Leaving Business Name empty stops the save with "Please fill the following mandatory fields before saving: Business Name is required."

![Required field message](images/find-customers/32-prospect-save-error.png)

- On the sandbox the Website box accepted text that is not an address (see bug FC-09).

**Who can see or change it.** System Manager, Reckon Vendor Superuser and Sales Agent Admin can read, write, create and delete. Sales Agent Manager and Sales Agent User can read, write and create (not delete). Records belong to your company; you only see your own company's records.

**Related records.** Sales Discovery Campaign, Sales Source Connector, Sales Research Report, Sales Qualification, CRM Lead and CRM Organization, the person's campaign history.

*Not pressed on the form:* Approve, Defer, Reject, Merge Into…, Research Website, Score Again, Create CRM Lead, Open in CRM, Propose.

---

## 4. Coverage map

### What this is for
The page has a table of cities and business types, and a map of the cities. In the table, each number says how many prospects you hold there, so you can see at a glance where you have plenty and where you have almost none.

### When you would use it
- A sales manager plans next month's searches and wants to target the cities with the fewest leads.
- An owner asks "do we cover Gazipur?" and wants a quick answer.
- A team lead clicks a number to open exactly those leads in Review new leads.

### Details
A table and a map that show how many prospects you hold in each city and business type, so you can see where you are thin. **Who uses it:** sales managers.

### How to open it
Menu **Find customers → Coverage map**.

### Screen tour
![Coverage map](images/find-customers/40-coverage-map.png)

1. **Show** drop-down: *All prospects*, *Waiting for review*, *Approved*, *Deferred*, *Rejected*. The total ("60 prospects") follows it.
2. **Download as CSV** saves the grid as a file (not pressed: it downloads a file).
3. **Two tabs**: **Table view** (opens first) and **Map view**. The screenshots show the table, and were taken before the tabs were added.
4. **The grid** (Table view): one row per city (with the city's total in brackets), one column per business type. Each cell shows a number; darker means more. Rows named *No city* and columns named *No type* collect records without that detail.
5. **Cities you search with few prospects** (a list of thin places), or, when you have not named cities, the note "You have not named the cities you want to cover yet" with **Choose cities**, which opens Find customers.

### Map view
Press **Map view**. Each circle is a city, and the number in it is how many prospects you have there; bigger circles mean more. Circles sit at the city centre, not at street addresses. The background map is OpenStreetMap, fetched by your browser; no prospect details are sent to it.

- Click a circle for a small window with the city's business types and their numbers. Click one to open those leads in Review new leads, or **Open all in this city**.
- Cities the app cannot place are listed under the map (*Not shown on the map, because we do not know where these places are*). Click a name to open its leads.
- If you see *The map could not be opened. The table view still works.*, use Table view.

The **Show** filter works for both tabs. Map view was not tried for this manual; it is described from the app's own labels.

### Tasks
**See only approved leads.** Choose *Approved* in Show. The grid and the total update.

![Approved only](images/find-customers/41-coverage-map-approved.png)

**Open the leads in a cell.** Click a number. You land on Review new leads with the city (and business type) already filtered, with the status you chose in Show (*To review* if you chose All).

![Click through](images/find-customers/43-coverage-click-through.png)

**Empty result.** Choosing a status with no leads shows "No prospects match this filter. Show all prospects to see everything you have." and a **Show all prospects** button.

![Empty filter](images/find-customers/42-coverage-map-empty-filter.png)

### Common problems
| You see | What to do |
|---|---|
| "We could not load the map right now. Please try again in a moment." | Press **Try again**. |
| "No prospects yet. Run a search…" with **Find customers** | You have no leads. Start a search. |
| "{n} smaller cities are not shown." | Only the largest cities are drawn. |
| "Only the first 20,000 prospects were counted." | Very large databases are counted partly. |

### Good to know
- The table is wide: scroll sideways to see all business types. It fits a 390 px phone screen with its own sideways scroll.
- Business-type columns come from the industry text saved on each lead, so odd industry text makes odd columns (see bug FC-06).

---

## Tested and not tested
- **Tested in the browser:** every page above at 1440 px; Find customers, Review new leads and Coverage map at 390 px; all five steps, source cards, profile fields, preview searches; every filter group, tabs, sorting list, selection bar, Add tag (empty), approve confirmation (No), the three read-only dialogs; list, new form, required field, saving, form menus, CRM copilot, Campaign history, Propose CRM change dialog (closed), Merge dialog (closed); map filters, click-through, empty state.
- **Not tested, and why:** anything that spends allowance or changes shared data (Research my market, Start discovery, Suggest with AI, Enable source, Approve/Reject/Put aside with Yes, Merge, Research again, Assign owner, Add to campaign/list, Save/Delete view, CRM sync, Score Again, Research Website, Create CRM Lead, CSV download); the Chrome extension and CSV import flows (other chapters); keyboard navigation (read from code only).

## Records made while testing
See the end of [find-customers-bugs.md](find-customers-bugs.md).
