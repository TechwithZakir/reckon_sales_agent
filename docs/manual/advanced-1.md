# Advanced 1: record types for campaigns, audiences and research

These are the "Advanced" record types (DocTypes). Most people never need them: the friendly pages (Campaigns, Campaign Studio, Capture Studio, Find customers) change the same records. Open them directly when you want a plain list, a filter, or to fix one field. All screenshots are from the test site, in the light theme.

**How to open any of them:** type the name in the search box at the top left of the Sales Agent app (for example "Sales Segment") and pick the list, or use the sidebar section **Advanced**. Every list has the same tools: ID / Company / name filter boxes, **Filter**, a sort menu (default "Last Updated On"), page sizes 20 / 100 / 500 / 2500 at the bottom, and a purple **Add …** button at the top right. Your company is filled in for you and you only see your own company's records.

**Who can do what** (roles): *Reckon Sales Agent User* can read most of these, and also create campaigns and lead searches. *Manager* and *Admin* can create and edit setup records. Message activity, campaign people, AI advice and research reports are written by the app, so only read access is given to normal roles.

## 1. Sales Capture Form (Signup forms)
![List](images/advanced-1/01-capture-form-list.png)
**Purpose.** A signup form that visitors fill in on your website, as a popup, or on a page of its own. **Created by** a person, normally in Capture Studio ("Signup forms and lists"); the plain form here is for quick fixes. The list says: change them from "Signup forms and lists"; this list is only for finding one quickly. List filters: Status (Draft, Published).

![New form](images/advanced-1/02-capture-form-new.png)
![Saved form](images/advanced-1/02c-capture-form-saved.png)

| Field | What to enter / what it shows | Required | Example |
|---|---|---|---|
| Company | Filled in for you | Yes | Your company |
| Form name | Your name for it | Yes | Newsletter signup |
| Public key | Made by the app, never changes; part of the form's public address (read only) | Auto | 6d23dbaf02 |
| Status | Draft or Published | No (Draft) | Draft |
| Shown as | Embedded, Popup or Hosted page | No | Hosted page |
| Headline, Short text under the headline, Button | What visitors read | No | "Stay in the loop", "Subscribe" |
| Fields (JSON) | The questions, as a code list. Starts with Email. Edit in Capture Studio instead | No | email, required |
| Agreement text, Visitors must tick the agreement | The consent sentence and whether it is compulsory | Needed if Published with the tick on | "I agree to receive emails" |
| Offer an SMS opt-in, Offer a WhatsApp opt-in | Extra consent boxes | No | |
| Ask them to confirm by email | Double opt-in: people are emailed only after they click the confirmation link | No | |
| Tags to add | Comma separated | No | newsletter, website |
| Thank-you message / Go to this address instead (https) | What happens after signup | No | |
| Accent colour, Websites that may show this form, Popup opens (Delay, Scroll, Exit intent), Popup delay | Look and placement. Websites: one https address per line; empty means any website | No | https://www.example.com |
| Signups, Confirmed, Last signup | Counts kept by the app (read only) | Auto | |

**Tested.** Save with no name: "Form name is required." A thank-you address starting with `http://`: "The thank-you address must start with https://." Broken Fields text: "The form's fields are not valid." A bad colour or a website line that is not https is **silently corrected or dropped**. Publishing with the agreement tick on and no agreement text is refused ("Write the agreement text visitors tick, or switch the agreement off."; from the code, not pressed). **Not tested:** publishing (it would open a public page).
**Related:** receipts of signups, Campaign Studio, Audiences (people who sign up can be tagged and grouped).

## 2. Sales Segment (Segments)
![List](images/advanced-1/03-segment-list.png)
**Purpose.** Saved rules that pick people. They are re-checked every time the segment is used, so it is always current. **Created by** a person (Campaign Studio has the friendly builder). The list shows the test segments `MAN-advanced-1 ...`.

![New form](images/advanced-1/04-segment-new.png)
![Saved](images/advanced-1/04b-segment-saved.png)

| Field | Meaning | Required | Example |
|---|---|---|---|
| Company | Filled in | Yes | |
| Segment name | Your name | Yes | Warm leads with email |
| Description | Note to yourself | No | |
| Match | All (every rule) or Any (at least one) | No | All |
| Rules (JSON) | The rules as a code list: each rule has `field`, `op`, `value`. Fields include joined, opened, clicked, replied, sent, tag, city, industry, source, fit_score, has_email, has_phone, sms_consent, whatsapp_consent, confirmed, temperature, email_check | Yes (at least one) | `[{"field":"has_email","op":"yes"}]` |
| People now / Counted at | Size and time of the last count (read only) | Auto | |

**Tested.** Not-JSON text: "The segment's rules are not valid." A rule without a known field: "Rule 1: Choose what to check." Valid rules saved as `SEG-01621`. People now stays 0 until it is counted (see bug A1-07). **Used by:** Audiences of type Segment, campaigns and automations.

## 3. Sales Audience (Audiences)
![List](images/advanced-1/05-audience-list.png)
**Purpose.** A saved list of who a campaign goes to. **Created by** a person (Campaign Studio or here). The list shows Audience name, Who is in it, People.

![Record](images/advanced-1/06-audience-record.png)
![Segment audience](images/advanced-1/06b-audience-new.png)
![After Count people](images/advanced-1/06c-audience-counted.png)

| Field | Meaning | Required |
|---|---|---|
| Company | Filled in | Yes |
| Audience name | Your name | Yes |
| Who is in it | Prospects, CRM Leads, CRM Contacts, Customers, Specific people, Segment | Yes |
| Segment | Shown when "Segment" is chosen | Then yes ("Segment is required.") |
| Description | Note | No |
| Statuses, Source, Owner, City, Industry, Minimum fit score, Only people with an email / phone | Narrow the list (fit score must be 0 to 100: "The minimum fit score must be between 0 and 100.") | No |
| People (table) | The chosen people for "Specific people" | No |
| Permission for SMS and WhatsApp: "These people agreed…", How they agreed | Tick only if you hold their consent | No |
| People, With an email, With a phone, Last counted | Counts (read only) | Auto |

**Buttons.** **Count people** counts the audience now (tested: 6 people, 3 with an email, 6 with a phone, and the time was filled). **Campaign Studio** opens the studio. **Save.** Managers can create and edit but not delete; users can only read.

## 4. Sales Campaign (Campaigns list)
![List](images/advanced-1/07-campaign-list.png)
**Purpose.** One outreach campaign: who, what to say, when. **Created by** a person. The friendlier view is the "Campaigns" page. List shows Campaign name and Status, with a banner pointing to "Campaigns".
**Statuses.** Draft, Pending Approval, Approved, Active, Paused, Completed. The status cannot be typed in; it changes through the buttons.

![Record](images/advanced-1/08-campaign-record.png)
![New](images/advanced-1/08b-campaign-new.png)
![Steps](images/advanced-1/08d-campaign-steps.png)

| Field | Meaning | Required |
|---|---|---|
| Company, Campaign Name | | Yes |
| Status | Read only | Auto |
| Channel | Omni-channel or Email | No |
| Offer, Goal (Book a meeting, Re-engage, Upsell, Event invite), Message Language (English, Bangla) | What the messages say | No |
| Write For Segment | A Targeting Profile; the writer uses its needs and buying signals | No |
| Discovery Campaign / Audience | Who it goes to. Leave Audience empty to use the lead search | No |
| Minimum Fit Score (default 60), Daily Limit (default 25), Start Date, End Date | Limits; end before start gives an error | No |
| Pilot, Hold-out %, Pilot Audience Limit | Pilot with a group that gets nothing, to compare; Pilot Verdict (too_early, iterate, scale, stop) and result are filled by the app | No |
| Steps (table) | Each message: step number, channel, delay in days, subject, body, AI personalisation | Yes (one row at least) |
| Content Check, Issues to Review | Result of "Check Content" (Not checked, Passed, Needs review) | Auto |
| Approved By / On / Audience Size | Who approved it | Auto |
| Outcomes | Member, Sent, Reply, Positive Reply, Meetings Requested, Unsubscribe, Bounce, Opened, Clicked, Converted, CRM Tasks counts | Auto |

**Buttons** (top of the form, depends on status): **Submit for Approval** (Draft or Paused), **Approve and Start** (Pending Approval; asks you to confirm; if the content check found issues it asks you to confirm you have read them), **Write with AI** (replaces the steps with an AI draft from your approved Knowledge Library), **Check Content**, **Pause**, **Actions > Add New Members / Draft Due Messages / Send Approved Now**, **View > Messages to Approve / Members / Events / Analytics**, **Analyze with AI**. Anything sent still needs your approval first. The orange banner on the sample record reads "AI claim check could not run: The AI service did not accept the key. Ask your administrator to check it in Integrations." **Not pressed:** all of these buttons (they spend AI credit or lead to sending).
**Tested.** A new form should come with two example steps; before the fix it showed one blank row and refused to save (bug A1-01, fixed in code, shows after the next deploy). Phone view:

![Phone](images/advanced-1/25-campaign-list-phone.png)

## 5. Sales Campaign Member (People in campaigns)
![List](images/advanced-1/09-member-list.png)
**Purpose.** One person inside one campaign, with where they are in the sequence. **Created by** the app when a campaign is approved or refreshed; people normally do not add them. List: ID, Campaign, Prospect, Status.
**Statuses.** Eligible, Ineligible, Active, Completed, Stopped, Converted, Holdout (kept out on purpose in a pilot).

![Record](images/advanced-1/10-member-record.png)

Fields: Company, Campaign (required), Prospect, CRM Lead, Audience, Email, Phone, Status, Eligibility Reason, Sequence Position, Next Action On, Last Event, Stop Reason. Read only: Came from, Reply Classification, Converted On. The record also shows two internal keys (hidden in the screenshot; bug A1-02). **Button:** **Stop Sequence** appears on people who are still going through the sequence (from the form script; not pressed). Read access for all roles; Admin and Manager cannot edit.

## 6. Sales Communication Event (Message activity)
![List](images/advanced-1/11-event-list.png)
**Purpose.** The history of what happened to each message: drafted, approved, sent, delivered, opened, clicked, replied, unsubscribed and so on. **Created by** the app only. List: ID, Event Type, Campaign.
**Event types.** drafted, approved, sent, dry_run (a rehearsal, nothing sent), delivered, bounced, replied, positive_reply, meeting_requested, out_of_office, unsubscribed, complained, failed, stopped, task_created, auto_approved, approval_invalidated, received (an incoming message), call_interested, call_callback, call_not_interested, call_wrong_number, call_no_answer, opened, clicked, read.

![Record](images/advanced-1/12-event-record.png)

Fields: Company, Event Type, Campaign, Member, Message, Channel (for example Web Chat), Reply Class, Event Time, Detail. Two technical ids (Provider Message Id, Idempotency Key) are also shown and are hidden in the screenshot (A1-03). Read only for normal roles.

## 7. Sales Campaign Insight (AI campaign advice)
![List](images/advanced-1/13-insight-list.png)
**Purpose.** A saved piece of advice about how a campaign is doing. **Created by** the app when you press **Analyze with AI** on a campaign (not pressed: needs the AI key). The sample in the screenshots was typed in by hand as test data. Fields: Company, Campaign (required: "Campaign is required."), Generated On, Model, Summary, Recommendations, Metrics (the numbers behind it). The campaign shows the latest one under "Latest Insight".

![Sample insight](images/advanced-1/14-insight-new.png)

## 8. Sales Business Profile (Your business profile)
![List](images/advanced-1/15-profile-list.png)
**Purpose.** What your company sells, to whom, and how it should sound. Everything the agents write or search is based on it. **Created by** a person (onboarding reads your website and fills it). One per company.

![Record](images/advanced-1/16-profile-record.png)

| Field group | Fields |
|---|---|
| Basics | Business Name (required), Website; "Website reading" (Reading website, Done, Failed) shows how the website scan went |
| What You Sell | What You Sell (one or two sentences) |
| Your Offer | Products and Services, Problems You Solve (one per line) |
| Ideal Customer | Target Industries, Business Types, Buyer Roles, Regions, Size Signals, Search Languages |
| Leave Out | Competitors, Exclusions |
| Brand Voice | Brand Voice, Never Say (banned phrases) |
| Your Best Customers | Best Customers, "Imported From CRM On" (read only) |
| Market Research | Latest Market Brief (read only link) |

Manager and Admin can edit; users can read.

## 9. Sales Market Brief (Market briefs)
![List](images/advanced-1/17-brief-list.png)
**Purpose.** An AI research summary of your market with suggested segments to target. **Created by** the app from the business profile. **Statuses.** Researching, Ready, Approved, Failed. The status and the research facts are read only.

![Record](images/advanced-1/18-brief-record.png)

Fields: Title, Business Profile (required), Status, Researched On, Method, Search Providers, Search Requests, Summary (Market Summary), **Segments to Target** (a table you can edit before approval), Evidence and Gaps (Sources Read, What Is Still Unknown), Approval (Approved By / On, Targeting Profiles Created: approving makes Targeting Profiles).

## 10. Sales Targeting Profile (Who to target)
![List](images/advanced-1/19-targeting-list.png)
**Purpose.** A reusable description of the kind of company to find: market, size, industries, keywords, places. **Created by** a person, or by approving a market brief. List: Profile Name, Market.

![Record](images/advanced-1/20-targeting-record.png)
![After saving a new one](images/advanced-1/20b-targeting-saved.png)

Fields: Profile Name (required), Market (B2B, B2B2C, B2G), Company Size (Any, Micro 1-9, Small 10-49, Medium 50-249, Large 250+), Industries, B2B Segments, Keywords, Interests / Needs, Exclude Keywords, Locations (table); the AI suggestions and their date are read only.
**Buttons.** **Suggest with AI** (not pressed, uses AI), **Preview Searches** (tested: lists each search with "Max results", for example "knit, woven" with 20; nothing is run), **New Discovery Campaign**, **Save**.

![Preview Searches](images/advanced-1/20c-targeting-preview.png)

## 11. Sales Discovery Campaign (Lead searches)
![List](images/advanced-1/21-discovery-list.png)
**Purpose.** A lead search: which source to use, what to look for, how many. **Created by** a person, by Autopilot, or from a Targeting Profile. **Statuses.** Draft, Planned, Running, Completed, Cancelled.

![Record](images/advanced-1/22-discovery-record.png)
![New, planned](images/advanced-1/22c-discovery-plan.png)

Fields: Campaign Name and Source Connector (both required; "Campaign Name is required." and "Source Connector is required."), Qualification Profile, Targeting Profile, Expand Searches with AI, Industries / Categories, Keywords, Locations (one per line), Ideal Customer Profile, Offer / Product, Target Count (1 to 5000: "Target count must be between 1 and 5000."), Per Query Limit, Research New Prospects Automatically, Run Automatically (Daily, Weekly, Monthly) and time, Planned Queries (table), results counts (Prospects Found, Duplicates Found, Qualified Count, Last Job).
**Buttons.** **Preview Plan** (tested: the message "Searches planned" appears and the status becomes Planned), **Start Discovery** (appears when planned; asks "Run N searches now?"; **not pressed**, it spends provider money), **View > Job / Prospects / Review Queue**.

## 12. Sales Research Report (Research reports)
![List](images/advanced-1/23-report-list.png)
**Purpose.** The saved result of researching one prospect's company. **Created by** the app. **Statuses.** Done, Partial, Failed, Blocked, Skipped. List: ID, Prospect, Status (46 reports on the test site).

![Record](images/advanced-1/24-report-record.png)

Fields: Company, Prospect (required), Status, Researched At, Expires On, Method (rules, or rules+ai), Model, Prompt Version, Findings (Summary, Recommended Offer, Pages Reviewed, Facts table, Unknowns, Error). A Failed report has an Error and no summary. Read only for normal roles.

## Good to know
- Nothing here sends anything by itself. Sending needs an approved campaign and approved messages.
- Test records are named `MAN-advanced-1 ...`; see `advanced-1-bugs.md` for the bug list and the clean-up list.
