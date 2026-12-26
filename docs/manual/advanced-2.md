# Advanced (part 2): scores, tasks, facts, social, rules, sources, usage and logs

A short overview of this chapter: these are the raw records behind the normal Sales Agent pages.
You rarely need it day to day, but it is where you go to see why a lead was scored a certain way, whether a background
search finished, which facts and posts exist, what the rules and sources are, and how much of your plan has been used.
Managers can fix some of these by hand; the system-written ones (scores, tasks, usage, activity) are read only.

These are "record types" (DocTypes). Most business users never need them,
because the normal pages (Find customers, Campaigns, Social Content Agent, Settings) show the same information in a friendlier
way. Use these lists when you need to look at the raw records, check why something happened, or fix one record by hand.

How to open them: Facts the AI may use, Social accounts, Scoring rules, Lead source settings, Provider usage and Platform settings are in the left menu under **Advanced** (at the bottom). **Lead scores, Background tasks, Social posts, Usage and limits and Activity log are not in the menu any more**: type the record type name in the search box (for example "Sales Qualification" for Lead scores), or use the screen that shows the same information (a lead's own page, Content Calendar, Costs and Usage).
All screenshots were taken on the test site (light theme, English).

| Menu name | Record type | Who sees it | Created by |
|---|---|---|---|
| Lead scores | Sales Qualification | everyone with the Sales Agent; managers can override | the app (scoring) |
| Background tasks | Sales Discovery Job | everyone read only | the app |
| Facts the AI may use | Sales Knowledge Item | everyone read; managers add; admins delete | a person |
| Social posts | Sales Social Post | everyone read; managers add | a person or the Content agent |
| Social accounts | Sales Social Account | everyone read; managers add | a person, or the Connect button on Integrations |
| Scoring rules | Sales Qualification Profile | everyone read; managers add | the app on setup, then a person |
| Lead source settings | Sales Source Connector | everyone read; managers add | the app on setup, then a person |
| Usage and limits | Sales Usage Ledger | everyone read only | the app |
| Activity log | Sales Agent Activity | everyone read only | the app |
| Provider usage (vendor) | Sales Provider Usage | platform staff only | the app |
| Platform settings (vendor) | Sales Agent Platform Settings | platform staff only | platform staff |

Roles in short. **User** can only look. **Manager** can look and add or edit. **Admin** can also delete the records that
people create (facts, posts, accounts, rules, sources). The system-written lists (scores, tasks, usage, activity) are read
only for Admin, Manager and User. **System Manager** and **Reckon Vendor Superuser** (platform staff) can do everything,
and only they can open Provider usage and Platform settings.

Things that look the same on every list: a search row (ID, Company and a few more boxes), **Filter**, a sort picker (default
**Last Updated On**), a count ("20 OF 46"), page sizes 20, 100, 500 and 2500 at the bottom, and a blue **Add** button at the
top right. Each row ends with how long ago it changed and a comment count.

---

## 1. Lead scores (Sales Qualification)

**What this is for.** Every lead the agent finds gets a score out of 100 so you can tell the promising ones from the weak ones. This screen keeps each score and the reasons behind it, so a result is never a mystery.

**When you would use it.**
- A sales rep asks why a good-looking company was marked Not Qualified and opens its score to see which part was low.
- A manager disagrees with a score and uses Override Result to correct it, with a reason.
- Someone checks that old scores were made with the rules they expect.

**In detail.** One record is the score the agent gave one lead ("Prospect") and the reasons. Use it to see why a lead
was marked Qualified, Needs Review or Not Qualified. **Created by** the scoring engine, never by hand.

![Lead scores list](images/advanced-2/01-list-lead-scores.png)

**List columns.** ID (SQ-000000), Prospect, Result (coloured label), Fit Score. Filter by Company. This is the only list in
the group that is renamed to its menu name ("Lead scores"); the others still show the technical name (see bug ADV2-01).

**The record.**

![A lead score](images/advanced-2/02-form-lead-score.png)

| Field | What it shows | Required | Example |
|---|---|---|---|
| Company | The business account that owns the record | yes | Reckon Technologies Ltd. |
| Prospect | The lead that was scored (click to open) | yes | Textile Care Services |
| Profile, Profile Version | Which scoring rules were used and their version (blank/0 on older records) | no | |
| Scoring Version | The scoring method | read only | score-v1 |
| Result | Qualified, Not Qualified or Needs Review | read only | Qualified |
| Industry Fit, Operational Complexity, Need Signal, Scale, Evidence Quality | The five scores, 0 to 100 | read only | 50, 60, 80, 80, 83 |
| Fit Score | The weighted total of the five scores above | read only | 67.800 |
| Buying Signal Score, Evidence Confidence | How strong the buying signs are, and how sure we are | read only | 80, 83 |
| Contactability | Whether we have a way to reach them | read only | Contactable |
| AI Fit Score, AI Intent Score, Combined Score | The AI's opinion and the blended score (0 when AI was not used) | read only | 0, 0, 67.800 |
| Deal Probability, Probability Model | Chance of winning, and the method | read only | 70.3% |
| AI Rationale, AI Risks | The AI's reasons and risks, when AI was used | read only | |
| Explanation, Unknowns | Plain sentences: what was found and what is missing | read only | "2 need signal(s) on the website." |
| Override Result, Override Reason, Overridden By | A person's decision that replaces the Result | filled by the button | Qualified |

**Statuses (Result).** *Qualified*: the Fit Score reached the Qualify Threshold of the scoring rules (60 in the default
rules). *Needs Review*: between the Review Threshold (40) and the Qualify Threshold; a person should look. *Not Qualified*:
below the Review Threshold. A person's override wins over the score.

**Buttons.**
- **Override Result** (top right): opens a small window "Human override" with **Result** (Qualified, Not Qualified, or empty
  to remove the override) and **Reason**, then **Submit**. It records who did it. Opening and closing the window was tested;
  Submit was **not pressed** because it changes a real lead's decision.
- **Prospect**: opens the lead.

![Override window](images/advanced-2/03-lead-score-override.png)

Do not type in the score fields: they are protected and the app puts them back. **Related:** Sales Prospect (the lead),
Sales Qualification Profile (the rules).

---

## 2. Background tasks (Sales Discovery Job)

**What this is for.** Searching for leads, researching them and scoring them takes time, so the app does it in the background. Each task here is one of those jobs, with its progress and its result.

**When you would use it.**
- A sales rep started a lead search an hour ago and wants to know if it is still running or has failed.
- A manager sees that no new leads arrived and checks which task stopped and why.
- Support asks for a task ID to find out what went wrong.

**In detail.** A task that the app runs in the background (a lead search, research, scoring or a campaign step). Look
here when a search seems stuck. **Created by** the app, never by hand.

![Background tasks list](images/advanced-2/04-list-background-tasks.png)

List columns: ID (SDJ-000000), Job Type, Discovery Campaign, Status. Filter by Company.

![A background task](images/advanced-2/05-form-background-task.png)

| Field | What it shows |
|---|---|
| Company | Owner account (required) |
| Job Type | Discovery, Research, Qualification or Campaign |
| Discovery Campaign | The lead search it belongs to (opens with the **Campaign** button) |
| Reference Doctype / Reference Name | The other record it works on, if any |
| Status | Queued, Running, Completed, Failed or Cancelled |
| Idempotency Key | A label that stops the same task running twice (read only) |
| Cancel Requested | Ticked when someone asked it to stop |
| Progress Total, Progress Done | How many items are planned and finished |
| Created Count, Updated Count, Duplicate Count, Retry Count | What the task did |
| Started At, Finished At | Times |
| Error Code, Error Detail | Why it failed (technical wording) |

**Statuses.** *Queued*: waiting. *Running*: working (the form refreshes by itself every 5 seconds). *Completed*: done.
*Failed*: stopped by an error; read Error Code and Error Detail. *Cancelled*: stopped on request.

**Buttons.** **Campaign** opens the lead search. **Cancel Job** appears only while a task is Queued or Running and asks
"Stop this job after the current search?"; it was not pressed (no running task on the test site).
Saving an empty new task is refused with "A background task needs a campaign or a reference. These tasks are created
automatically."

![Blank save refused](images/advanced-2/06-background-task-blank-save.png)

Note: before the fix recorded as ADV2-03, this blank New form also showed a **Cancel Job** button.

---

## 3. Facts the AI may use (Sales Knowledge Item)

**What this is for.** The AI may only state facts about your business that a person has approved. This list is that approved wording: products, prices, offers and answers to common questions.

**When you would use it.**
- A manager adds the new price list so messages quote the right figures.
- A marketer fixes a delivery promise that changed; the fact goes back for approval.
- Someone removes an old offer so the AI stops mentioning it.

**In detail.** The approved facts about your business (products, prices, offers, FAQ and so on). The AI writes messages
and posts only from approved facts. Pricing and Offer items are the only source of prices, discounts and offers. **Created
by** a person (or copied from the business profile).

![Facts list](images/advanced-2/07-list-facts.png)

List columns: Title, Category, Status. Search by Title; filter boxes for Category and Status.

![An approved fact](images/advanced-2/08-form-fact-approved.png)

| Field | What to enter | Required | Example |
|---|---|---|---|
| Company | Owner account | yes (filled for you) | Reckon Technologies Ltd. |
| Title | A short name | yes | Reckon DMS (from business profile) |
| Category | Product, Service, Pricing, Offer, FAQ, Proof, Policy, Brand or Competitor | yes | Product |
| Status | Draft, Approved or Retired (you cannot type it) | no | Approved |
| Language | Any, English or Bangla | no | Any |
| Valid Until | After this date agents stop using it (use for offers and prices) | no | |
| Source | A web address showing where the fact comes from | no | |
| Content | The exact wording agents may state; they never add figures, clients or claims beyond it | yes | |
| Approved By, Approved On | Who approved it and when (automatic) | no | |

**Statuses.** *Draft*: not used by agents. *Approved*: agents may use it. *Retired*: no longer used. Editing the Title,
Category, Content, Language or Valid Until of an Approved fact sends it back to **Draft** with the message "Changed after
approval: agents will not use it until it is approved again."

**Add one (tested).** Click **Add Sales Knowledge Item**, fill Title, Category and Content, press **Save** (or Ctrl+S).
Saving with Title or Content empty shows "Missing Fields: Title is required. Content is required."

![Missing fields](images/advanced-2/10-fact-missing-fields.png)

![A saved draft fact](images/advanced-2/09-form-fact-draft.png)

**Approve** (blue button on a Draft fact) makes agents able to use it. It was **not pressed**, because an approved fact
changes what the AI says for the whole company. Related: Sales Business Profile, Sales Social Post.

---

## 4. Social posts (Sales Social Post)

**What this is for.** Every post written by you or the Social Content Agent is kept here with its status, from Draft to Published. It shows what waits for approval and what has already gone out.

**When you would use it.**
- A marketer writes a draft and sends it for approval.
- A manager checks which posts are still waiting for a decision.
- Someone looks up why a post did not go out and reads the error.

**In detail.** One post for one or more social accounts, with its approval history. The Social Content Agent pages
(Post Composer, Content Calendar) are the easier way to work with posts. Nothing is published without a person's approval.

![Social posts list](images/advanced-2/11-list-social-posts.png)

List columns: Topic, Status, Publish At. Filters: Company, Topic, Status.

![A post that failed to publish](images/advanced-2/12-form-social-post-failed.png)

| Field | What to enter | Required |
|---|---|---|
| Company | Owner account | yes |
| Topic | What the post is about (the AI writes from this and your approved facts) | yes |
| Status | See below (not editable) | |
| Publish At | Empty means "publish when approved and you press Publish". Times use the site time zone (Asia/Dhaka here) | no |
| Language | English or Bangla | no |
| Campaign, Audience Segment | Optional links | no |
| Main Text, Hashtags | The post text and extra tags added to each platform | no |
| Image, Image Alt Text, Link | The picture (pick it in the Post Composer), its description, and a web link | no |
| Accounts (table) | One row per account: Account, Platform, Caption for this platform, Status, Post URL | no |
| Content Check, Issues to Review | Automatic check: Not checked, Passed or Needs review | automatic |
| Approved By, Approved On, Published On | Filled by the app | automatic |

**Statuses.** *Draft* (being written), *Pending Approval* (waiting for a person), *Approved*, *Scheduled* (will publish at
Publish At), *Published*, *Partly Published* (some accounts failed), *Failed*, *Cancelled*. A published post cannot be edited:
create a new post. Changing an approved or scheduled post puts it back to Pending Approval.

**Buttons** (they change with the status): **Write with AI** (Draft; writes the captions from approved facts),
**Submit for Approval**, **Approve** (warns "The content check found issues. Approve anyway?" when there are issues),
**Publish Now** (asks "Publish to the selected accounts now?"). None of these four was pressed: they use AI credit or
publish to a real account.

**Add one (tested).** New, Topic and Main Text, Save: the post stays **Draft** with Content Check "Not checked" and the buttons
Write with AI and Submit for Approval.

![A saved draft post](images/advanced-2/13-form-social-post-draft.png)

---

## 5. Social accounts (Sales Social Account)

**What this is for.** This is the list of Facebook, Instagram and LinkedIn accounts the tool may post to. It shows whether each connection is on and working.

**When you would use it.**
- A marketer sees that posts fail and finds the account says it could not be reached.
- A manager turns off an account that should not post for now.
- Someone confirms which accounts are connected before a campaign starts.

**In detail.** A Facebook Page, Instagram, LinkedIn or other account that posts can go to. The easy way to add one is
the **Connect** button on the Integrations page; this list is for checking or fixing a connection.

![Social accounts list](images/advanced-2/14-list-social-accounts.png)

List columns: Account Name, a status label (Enabled or Disabled), Platform, Enabled tick.

![A social account](images/advanced-2/15-form-social-account.png)

| Field | What to enter | Required |
|---|---|---|
| Company | Owner account | yes |
| Account Name | Your own name for it | yes |
| Platform | Facebook Page, Instagram, LinkedIn, LinkedIn Lead Gen, X, TikTok or YouTube Shorts | yes |
| Enabled | Untick to stop posting to it | no |
| Page / Account / Organization ID | The number that identifies the page or account | yes |
| Access Token | The key your platform gave you. Stored safely and never shown again (it appears as dots) | yes |
| Token Expires On | When the key stops working | no |
| Connected by | Who connected it (automatic) | no |
| Receive messages here | Messenger and Instagram messages arrive in Conversations | no |
| Last Check, Last Error | The result of the last connection check, in the platform's own (technical) words | automatic |

A red banner appears when the last check failed: "This account could not be reached. Press Check Connection, or connect it
again from the Integrations page." The same Page or Instagram ID cannot be enabled for two companies.
Saving an empty new account shows "Account Name, Page / Account / Organization ID and Access Token are required."

![Missing fields](images/advanced-2/16-social-account-missing-fields.png)

**Check Connection** contacts the platform with the stored key. It was **not pressed** on the shared test accounts.
Never type or paste a real access token into a test record.

---

## 6. Scoring rules (Sales Qualification Profile)

**What this is for.** The scoring rules decide what a good lead looks like for your business: which kinds of company fit, which words show interest and how much each part counts.

**When you would use it.**
- A manager of a distribution company adds the words that show a good fit, so scores match the real market.
- Someone sees too many leads marked Needs Review and raises or lowers the thresholds.
- A new owner reads the rules to understand why leads are scored as they are.

**In detail.** The rules the scoring engine uses: thresholds, keywords and weights. Change them only if scores feel
wrong. Each company uses its oldest rule set.

![Scoring rules list](images/advanced-2/17-list-scoring-rules.png)

![The default rules](images/advanced-2/18-form-scoring-rules.png)

| Field | What it means | Required | Example |
|---|---|---|---|
| Company, Profile Name | Owner and name | yes | Default B2B profile |
| Version | Goes up by itself each time scoring fields change | no | 1 |
| Qualify Threshold | A Fit Score at or above this is Qualified | no | 60 |
| Review Threshold | At or above this (and below Qualify) is Needs Review | no | 40 |
| Target Industries | Industries you want, one per line | no | |
| Fit Keywords | Words that show a good fit, one per line | no | distributor, wholesale |
| Need Keywords | Words that show a current need | no | hiring, new branch |
| Negative Keywords | Words that rule a company out | no | |
| Weight Industry, Complexity, Need, Scale, Evidence | How much each score counts. The heading says "total 100" | no | 25, 25, 25, 15, 10 |

**Checks when you save.** Weights cannot be negative and cannot all be zero. Review must be at least 0, not above
Qualify, and Qualify not above 100. Tested with Qualify 30 and Review 50: the save was refused with the message below
(nothing was saved).

![Bad thresholds refused](images/advanced-2/19-scoring-rules-bad-thresholds.png)

A valid new rule set was **not saved**, because the app picks a company's oldest rules; adding another could confuse the
test company's scoring. Changing a rule changes future scores only; old Lead scores keep their Profile Version.

---

## 7. Lead source settings (Sales Source Connector)

**What this is for.** A lead source is a place the app searches for companies, such as a maps service, a web search or a CSV file. This list switches sources on or off and sets their limits.

**When you would use it.**
- A manager turns on the maps source before a new city campaign.
- Someone presses Check Connector to see whether a source is ready after a settings change.
- A manager lowers the searches per minute to stay inside a plan.

**In detail.** Where leads are searched for (Brave, Google Places, Scrapingdog, a CSV file, demo data and so on). Your
system provider switches the real sources on and holds the keys; here you set the policy for each source.

![Lead sources list](images/advanced-2/20-list-lead-sources.png)

List columns: Connector Name, status label, Connector Type, Enabled tick. The test site has 11, including duplicates named
"Demo data" and "Demo Data" (bug ADV2-05).

![A lead source](images/advanced-2/21-form-lead-source.png)

| Field | What it means |
|---|---|
| Company, Connector Name | Owner and name (required) |
| Connector Type | multi_source ("Smart Sources"), fixture (demo data), manual_import (CSV), brave_web_search, brave_place_search, brave_llm_context, google_places_api, serpapi, scrapingdog, apify and other google maps or search types, including two marked experimental (required) |
| Enabled | Switch the source on or off |
| Source Policy Reviewed | Must be ticked before any external source runs |
| Rate Limit Per Minute | Most requests per minute |
| Field Policy, Configuration | Advanced settings as JSON text; leave empty to use the defaults |
| Start URLs, Allowed Path Prefix, Max Pages per Search, Delay Between Requests, AI Extraction Fallback, Source Terms URL | Only for the website-directory crawler type |
| Last Health Status, Last Error | Result of the last check (read only) |

A blue note under the title explains the chosen type (for example the experimental headless-browser types warn that they are
unsupported by Google and restricted by its terms).

**Check Connector** asks the app if the source is ready. On a disabled test source it answered "Not ready: Connector MAN-advanced-2 test connector is disabled."

![Check Connector result](images/advanced-2/22-lead-source-check.png)

Never put keys in Configuration: keys are set by the platform vendor.

---

## 8. Usage and limits (Sales Usage Ledger)

**What this is for.** The app counts what your company uses each month, such as AI calls and discovered leads, and compares it with your plan. This list is that counter.

**When you would use it.**
- A manager sees the month's AI use is high and asks which campaign caused it.
- Someone checks how much of the monthly limit is left before a big search.
- Support compares the counter with an invoice question.

**In detail.** The meter. Each row records that your company used something this month, and the plan limits are compared
against these rows. **Created by** the app.

![Usage list](images/advanced-2/23-list-usage.png)

List columns: ID (random letters), Usage Type, Period (YYYY-MM), Quantity. 226 rows on the test site.

![A usage row](images/advanced-2/24-form-usage.png)

| Field | What it shows |
|---|---|
| Company | Who used it |
| Usage Type | Discovery Result, Research Page, AI Call, Message Sent or Support AI Call |
| Period (YYYY-MM) | The month |
| Quantity | How many |
| Reference Doctype / Reference Name | The record that caused the use (for example a campaign) |

The monthly totals and limits are shown on the **Costs and Usage** page; use this list to see which record used what.
Do not edit rows: changing them changes billing and limit checks.

---

## 9. Activity log (Sales Agent Activity)

**What this is for.** A diary of what every AI agent and every person did, and who approved it. It exists so you can always answer "who did this and when".

**When you would use it.**
- A manager is asked who approved a campaign and finds the entry.
- Someone investigates a strange message and traces the steps that led to it.
- An auditor reads the log for a given week.

**In detail.** A record of what every agent did and who approved it, useful for audits. **Created by** the app.

![Activity log list](images/advanced-2/25-list-activity-log.png)

List columns: ID, Action (for example content_checked, discovery_failed, campaign_submitted), Actor Type (user, system,
agent, provider), Agent (Research, Content, Engagement, Analytics, Governance, Conversations and others), Reference Name.
Filter boxes: Company and Agent. 469 rows on the test site.

![An activity row](images/advanced-2/26-form-activity.png)

| Field | What it shows |
|---|---|
| Company | Owner |
| Action | What happened (short code) |
| Actor Type, Actor | Who or what did it |
| Agent | Which agent |
| Policy Outcome | The approval rule result, when one applied |
| Reference Doctype / Reference Name | The record it was about |
| Summary | One plain sentence, e.g. "Needs review: 1 issue(s)" |
| Correlation Id | Groups the rows of one run |

If a search finds nothing the list says "No Sales Agent Activity found. Clear the filters to see all records."

![No results](images/advanced-2/27-activity-no-results.png)

---

## 10. Provider usage (vendor) (Sales Provider Usage)

**What this is for.** For platform staff: how many requests the platform sent to each outside search service each month. It helps keep the platform's own costs in check.

**When you would use it.**
- Platform staff see that one search service is near its monthly limit.
- Someone compares this month with last month to explain a cost rise.
- Staff decide whether to change which service the platform prefers.

**In detail.** For platform staff only: how many requests the platform made to each outside search service per
month, used to enforce the monthly provider budgets. **Created by** the app; row names look like `brave-2026-12`.

![Provider usage list](images/advanced-2/28-list-provider-usage.png)

![A provider usage row](images/advanced-2/29-form-provider-usage.png)

Fields (all read only): Key (the ID), Provider, Month, Requests. List filters: Provider and Month.

---

## 11. Platform settings (vendor) (Sales Agent Platform Settings)

**What this is for.** The one settings page for the whole platform, used by platform staff only. It holds the AI provider and keys, search service keys and the list of in-house companies.

**When you would use it.**
- Platform staff change the AI model for every company.
- Staff add a new in-house company so it needs no subscription.
- Someone checks which services are switched on before a release.

**In detail.** The one settings page for the whole platform, for platform staff only. It holds the AI provider, the
keys for search and social services, crawler limits, and the default monthly plan limits per company. It is a single page,
not a list, so there is no list view. Business users should not open it; this chapter describes it and was **read only**:
nothing was changed or saved.

![Platform settings](images/advanced-2/30-platform-settings.png)

Sections (click a heading to expand): **Vendor Use** (Internal Companies that need no subscription), **Claude AI** (Enable AI
for Tenants, Default AI provider, Anthropic API Key, address, AI Model, AI Effort), **OpenAI**, **Local AI
(OpenAI-compatible)**, **Company overrides** (let each company use its own AI or its own AI address), **Meta app**,
**LinkedIn app**, **Call transcription**, **Google Places API**, **Google Maps Lead Sources**, **Lead Search Routing**
(default providers, requests per market brief, Monthly Provider Budgets table), **Brave Search API**,
**Google Search Lead Sources**, **Website Research** (crawler user agent, timeouts, page limits), **Social Publishing**,
**Email Delivery Events** and **Default Plan Limits** (monthly discovery, research, AI, message and support AI limits per
company).

Key fields show only dots. Never copy a key into a note, a chat or a screenshot. Changing a switch here affects every
company, so only make a change with the owner's agreement. Save with the **Save** button at the top right.

---

## Phone screen (390 px)

**What this is for.** Showing that the same lists work on a phone, so a manager can check a score or usage on the go.

**When you would use it.** A manager away from the desk checks one lead's score before a call, or looks at this month's usage in a meeting.

The Lead scores list switches to a card layout with Result and Fit Score under each ID; the form is one column with the
buttons inside the "..." menu. No sideways scrolling was seen on any tested page. See bug ADV2-04 for the missing prospect
name.

![Lead scores on a phone](images/advanced-2/31-phone-lead-scores-list.png)
![A lead score on a phone](images/advanced-2/32-phone-lead-score-form.png)
![Usage on a phone](images/advanced-2/33-phone-usage-list.png)

## Common problems

- **"Missing Fields ... is required"**: fill the named fields and save again.
- **"Changed after approval: agents will not use it until it is approved again."** You edited an approved fact: press Approve again.
- **"The post changed after approval, so it needs approval again before it publishes."** Submit and approve the post again.
- **"This Facebook Page is already connected to another Company."** An enabled account with the same ID exists elsewhere.
- **"A published post cannot be edited; create a new post."** Copy it with Duplicate and edit the copy.
- **"The Review Threshold cannot be higher than the Qualify Threshold ..."**: set Review no higher than Qualify, both between 0 and 100.
- **A red "This account could not be reached" banner**: the platform rejected the key. Reconnect from Integrations.
- **Add button on a system list**: you can press it as platform staff, but these rows are meant to be written by the app only.

## Not tested, and why

Override Result Submit, Approve (fact and post), Write with AI, Submit for Approval, Publish Now, Cancel Job, Check Connection
(real accounts, shared data, money or real publishing). Saving a valid scoring rule set or Platform settings (shared
settings). Exporting, sharing, tagging, assigning and printing from the sidebar of a record (standard Frappe functions).

## Test records created (all prefixed MAN-advanced-2)

See the end of `advanced-2-bugs.md`.
