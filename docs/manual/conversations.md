# Conversations: Help Center, Support assistant, Chat and channels, Settings and Reports

This chapter covers the pages in the **Conversations** group of the left menu, apart from the Inbox itself:

| Menu label | Page address (after `/desk/sales-agent/`) | Who can open it |
|---|---|---|
| Help Center | `help-center` | Admin, Manager, User |
| Support assistant | `support-assistant` | Admin, Manager |
| Chat and channels | `conversation-inboxes` | Admin, Manager |
| Conversation settings | `conversation-settings` | Admin, Manager |
| Conversation reports | `conversation-reports` | Admin, Manager, User, Viewer |

It also covers the **Help Article** record type, and the **website chat** as a visitor sees it.

(Admin, Manager, User and Viewer are the "Reckon Sales Agent" roles. System Manager and Reckon Vendor Superuser can open
everything.)

Tested on the sandbox `erpdev.reckon.tech`, signed in as the owner, in English, with the light theme. Test records I made
are named `MAN-conversations ...`. Things I did not press, and why, are listed at the end of each page.

**In one minute:** customers reach you through *channels* (website chat, WhatsApp, email and others). Each channel is an
*inbox*. Your team answers in the Inbox. The pages in this chapter are where you set all of that up: the channels
(**Chat and channels**), how conversations are shared out and answered (**Conversation settings**), an optional AI helper
that answers from your own material (**Support assistant**), the public articles it can learn from (**Help Center**), and
the numbers (**Conversation reports**).

---

## 1. Help Center

### What it is for
A help center is a small public website (at `/help/your-address`) with articles your customers can read. You write and
manage the articles here. The Support assistant can use the same articles to answer questions.

**Who uses it:** a manager or administrator; a User can also open it.

**When you would use it**

- A shop owner wants customers to find delivery times without phoning, so they write a short article and publish it.
- A manager sees customers ask the same question every week, adds an article and files it under a topic.
- A team that sells in two languages writes the same article in each language so every customer reads their own.

### How to open it
Left menu → **Conversations** → **Help Center**.

### Screen tour
![The Help Center page](images/conversations/01-help-center.png)

1. **Top buttons.** **Add a help center** (a new public site), **Add a topic** (a group of articles) and **Add an
   article** (the blue button). On a phone these sit behind the **+** and **…** buttons.
2. **Help center card.** The name of the help center (a drop-down when you have more than one), a badge that says
   **Not public yet** or that it is public, its **Address** (for example `/help/qa-help`) and its **Languages**.
   - **Settings** opens the help center settings (below).
   - **Open to the public** makes the help center visible to everyone. Once it is public the button becomes **Make
     private** and a **View website** button appears. *Not pressed in this test, because it publishes.*
   - The line underneath counts the articles by status: **Published, In review, Drafts, Archived**.
3. **Topics.** Topics group your articles on the help center home page. **Add a topic** opens a small form.
4. **Article list.** Filters **Any status** (Draft, In review, Published, Archived), **Any language** and a box **Search by
   title**. Columns: **Title** (click it to open the article), **Status**, **Language**, **Views**, **Helpful** (yes / no
   votes from readers) and **Changed**. The line under the table says "Showing 2 of 2".

### Help center settings
![Help center settings](images/conversations/02-help-center-settings.png)

The same form is used for **Add a help center**. All fields:

| Label | What to enter | Required |
|---|---|---|
| Name | The name visitors see. | Yes |
| Web address | Letters, numbers and dashes. The help center will be at `/help/<this>`. | Yes |
| Main language | `en` or `bn`. | Yes |
| Also offer the other language | Tick to offer both English and Bangla. | No |
| Accent colour | For example `#2563eb`. | No |
| Contact link | Where visitors go when they cannot find an answer (`https://…` or `mailto:…`). | No |
| Websites your pictures come from | One website per line. Pictures from other websites are not shown. | No |
| Your own domain (optional) | Your own web address for the help center. | No |
| Hide from search engines such as Google | Tick to keep it out of search results. | No |

### Tasks

**A. Add a topic**
1. Click **Add a topic**.
2. Fill in **Name** (required), **Short description**, **Language** and **Order** (the number decides the position, lowest
   first).
3. Click **Save**. With an empty Name, a red line says **Please fill in “Name”.** and nothing is saved.

![Topic form with the empty-name message](images/conversations/03-help-center-topic-error.png)

**B. Write an article**
1. Click **Add an article**. The editor opens (title *New article*).
2. Type the **Title**, choose **Language** and **Topic** (optional) and write the **Text**. You can use `# heading`,
   `**bold**`, `- list` and `[link](https://…)`. The **Preview** on the right updates as you type.
3. Open **More options** to add a **Short summary**, tick **This article is a single question and answer**, tick **Hide
   this article from search engines**, or set a **Title for search engines (optional)**.
4. Click **Save draft**. A green "Saved" message appears and the article is saved as a **Draft**.

![The new article editor](images/conversations/04-help-center-new-article.png)

If the title is empty, a message says **Give the article a title.**

![Message when the title is empty](images/conversations/05-help-center-article-needs-title.png)

**C. Open and change an article**
Click its title in the list. A saved draft shows these buttons: **Save draft**, **Publish**, **Send for review**,
**Delete**, **Import from a web page or text**, **History** and **Write a translation**.

![An open draft with its preview](images/conversations/07-help-center-article-edit.png)

- **History** lists earlier versions (date, who, version).
  ![History](images/conversations/08-help-center-history.png)
- **Write a translation** creates the other-language version. If the help center does not offer that language yet, a
  message says **This help center does not offer that language yet. Add it to the help center first.**
- **Import from a web page or text** opens a small form: **Web page address** (a public page starting with `https://`, "we
  read the text; you review it before saving") or **Or paste text**, then **Import**. *Not pressed: it reads an outside
  web page.*
  ![Import form](images/conversations/06-help-center-import.png)
- **Publish**, **Send for review** and **Delete** were *not pressed*: Publish puts the article on the public website,
  Delete removes the record.

### What happens next
A saved article stays a **Draft** until someone presses **Publish**. Only published articles show on the public site and
can be used as a source by the Support assistant. The article's text is kept as written and converted to a safe web page.

### Common problems
- **"Give the article a title."** Type a title, then save again.
- **"This help center does not offer that language yet."** Open **Settings** on the help center and tick **Also offer the
  other language**.
- The article cannot be seen by customers: check the help center badge. It must say it is public, and the article must be
  **Published**.

### Good to know
- Nothing here sends anything to a customer. Publishing is the only step that makes content public.
- After the first **Save draft** of a new article the screen still says *New article* and the extra buttons (Send for
  review, Delete, History) only appear when you open the article again from the list (bug CV-019).
- Not tested: the public pages under `/help/...` (the sandbox help center is not public, and making it public is a setting
  change), **Send for review**, **Publish**, **Delete**, **Make private**.

---

## 2. Help Article (record type)

**What this is for:** each help article is stored as one record. You normally write articles in the Help Center page; this list is the plain table behind it.

**When you would use it**

- A manager wants to see every draft article at once and filter by language.
- Someone needs to export all articles to check them in a spreadsheet.
- A support lead wants to find one old article quickly by searching its title.


**Purpose:** one article of a help center. Normally you never need this list: you write articles in the Help Center page
above. The record type is useful to search, filter or export articles.

**How records are created:** by a person, through the Help Center editor (or **Add Help Article** here).

**How to open:** type `Help Article` in the search bar, or open it from the address `/desk/help-article`.

### List view
![Help Article list](images/conversations/09-help-article-list.png)

Columns: **Title**, **Status**, **ID**. Filter boxes: **ID**, **Company**, **Title**. Standard Frappe list buttons (Filter,
sort, **Add Help Article**, view switch, refresh).

### Form
![Help Article form](images/conversations/10-help-article-form.png)

| Label | What it shows or what to enter | Required | Example |
|---|---|---|---|
| Company | The tenant. Filled in by the app, cannot be changed. | Yes (automatic) | Reckon Technologies Ltd. |
| Portal | The help center the article belongs to. | Yes | QA Help Center |
| Category | The topic. | No | (empty) |
| Locale | `en` or `bn`. | No | en |
| Title | The article title. | Yes | MAN-conversations test article |
| Slug | The last part of the web address, made from the title. | Yes | man-conversations-test-article |
| Summary | Short summary. | No | |
| Body markdown | The text as written. | No | `# Delivery times …` |
| Body html | The finished web page text. Read only. | – | |
| Status | Draft, In review, Published, Archived. | No | Draft |
| Author | The person who wrote it. | No | |
| Position | Order in the list. | No | 0 |
| Published at | When it was published. | No | |
| View count, Helpful yes, Helpful no | Reader numbers. Read only. | – | 0 |
| Translation group | Links the English and Bangla versions. | No | |
| Version | Goes up with each save. Read only. | – | 2 |
| Plain text | Text without formatting, used for search. Read only. | – | |
| Is FAQ | Tick if the article is one question and answer. | No | |
| Hide from search engines | Tick to keep it out of Google. | No | |
| Search title | Title for search engines. | No | |

**Status meanings:** *Draft* only your team can see it; *In review* waiting for a manager; *Published* visible on the public
help center; *Archived* hidden, kept for the record.

**Who can see or change it:** Admin, Manager, System Manager and Vendor Superuser can read, write, create and delete. User
can read, write and create. Viewer can only read.

**Good to know:** the Desk form shows technical fields (Slug, Body html, Version, Translation group). Normal work should
use the Help Center page instead. Changing **Status** to *Published* directly in this form was *not tested*.

---

## 3. Support assistant

### What it is for
An optional AI helper that answers customers **only from the sources you add** (your articles, documents, web pages, a
question and answer) and **always names its sources**. When it is not sure it hands the conversation to a person. By
default nothing is sent to a customer unless you allow it.

**Who uses it:** an administrator or manager.

**When you would use it**

- A small team cannot answer chat at night, so the assistant prepares answers from its own articles for a person to approve in the morning.
- A manager wants to try the assistant on a question before any customer ever sees it.
- An owner wants to see how many assistant answers were used this month so there are no surprises on the bill.

### How to open it
Left menu → **Conversations** → **Support assistant**. (Also **Conversation settings** → **AI assistant**.)

### Screen tour
![What it knows](images/conversations/11-support-assistant-knows.png)

1. **Top bar.** A pill that says **The assistant is off** or on, the month's use ("**This month: 34 of 300 AI answers
   used**") with a bar, and a short reminder of how it behaves.
2. **Six tabs:** **What it knows**, **How it behaves**, **Where it answers**, **Try it**, **Its answers**, **Customer
   records**.

### Tab: What it knows

**What this is for:** the material the assistant is allowed to use. It answers only from these sources.

**When you would use it**

- A manager adds the delivery article so the assistant can answer delivery questions.
- Someone removes an out-of-date document so it is no longer used.

Shows a summary (Sources, Passages, Last refreshed, Out of date, Failed), the **search method** in use ("Keyword search,
with Claude's help" is the usual choice), the **Add a source** button and the table of sources: **Source**, **Kind**,
**Status**, **Passages** and the links **Refresh · Pause · Remove**.

**Add a source:** click it, choose **What do you want to add?**: **Help articles**, **Uploaded document**, **Web page**,
**FAQ** or **Knowledge item**. For **Help articles** you also choose the **Help center** and the **Language**.

![Add a source](images/conversations/12-support-add-source.png)

> In my test I clicked **Add** once with the default choice. That created the source "Help center articles" (kind Help
> articles, status Ready, 0 passages, because no article is published). It is listed in the bug file as a test record.
> I did not press Refresh, Pause or Remove.

### Tab: How it behaves

**What this is for:** the assistant's name, tone and limits, and whether it may answer by itself.

**When you would use it**

- An owner keeps it in suggestion mode so a person approves every answer.
- A manager sets a daily limit on AI answers to control cost.

![How it behaves](images/conversations/13-support-how-it-behaves.png)

| Label | Meaning |
|---|---|
| Turn the assistant on | The master switch. |
| Name your customers see | The name shown to customers (default "Assistant"). |
| How it should sound | For example: friendly and professional. |
| Guidelines | Anything it should always keep in mind about your business. |
| Topics it must never answer | One per line. These always go to a person. |
| What customers read when a person takes over | The hand-over message. |
| Languages it may use | `en, bn`. |
| When a customer writes Bangla in English letters, reply in | Bangla or English. |
| Safety: Sources an answer must show | How many sources an automatic reply must cite. |
| Safety: Most answers in one conversation before a person joins | Limit per conversation. |
| Safety: Daily limit of AI answers (0 = no extra limit) | Daily cap. |
| Websites the assistant may link to | One per line. Other links are removed from its answers. |
| Websites it may read as a source | Allowed web sources. |
| Helping your team | **Let my team ask for suggested replies, summaries and translations**, and **Close conversations that look finished** after a number of quiet hours. |
| Automatic replies | **Allow the assistant to reply to customers by itself.** Only a company admin can turn this on. It replies only inside working hours and only when its answer passes every safety check; everything else waits for your team. |
| Search | **How the assistant finds articles**: keyword search with Claude's help (usual choice), "Small help centre: Claude reads everything", or an advanced option that needs a separate embeddings provider. Also **Words that mean the same** (one group per line). |

*I did not save anything on this tab: it changes a shared setting.*

### Tab: Where it answers

**What this is for:** which inboxes the assistant may answer in.

**When you would use it**

- A manager lets it answer on the website chat but not on WhatsApp.

![Where it answers](images/conversations/14-support-where-it-answers.png)

For each inbox you choose one level: **Off**, **Only helps my team**, **Writes replies for my team to approve**, or **Replies
by itself** (for WhatsApp: **Answer on WhatsApp by itself**, only inside the 24 hours after the customer's last message).
For WhatsApp there are also **Test mode** (the assistant writes its replies but does not send them; on by default) and
**Trust new contacts** (without it, the first reply to someone you have never written to waits for approval). Turning on
automatic replies or turning off test mode asks you to confirm first. *Not changed in this test.*

### Tab: Try it

**What this is for:** ask a question as a customer would and see the answer, without sending anything.

**When you would use it**

- A manager checks what it says about returns before switching it on.

![Try it, empty question](images/conversations/15-support-try-it-empty.png)

Type a question as a customer would and click **Ask**. "Nothing is sent to anyone and nothing is saved." With an empty
box a message says **Type a question a customer might ask.** *I did not ask a real question: it can use one of the month's
AI answers.*

### Tab: Its answers

**What this is for:** a record of what it answered and why, so you can check its work.

**When you would use it**

- A manager marks answers good or not good to see where sources are missing.

![Its answers](images/conversations/16-support-its-answers.png)

A log of what the assistant did: date and time, the outcome (for example **Handed off** or **Drafted**), the customer's
question, the answer and the sources it used. Under each, **Good answer** and **Not good** record your opinion. *Not
pressed: they save feedback.* The outcome line also shows internal codes (for example `no_knowledge`, `data_failed`):
see bug CV-020.

### Tab: Customer records

**What this is for:** lets the assistant look up a customer's own orders, invoices or meetings. Every lookup is off until you switch it on.

**When you would use it**

- A customer asks where their order is and the assistant can read their delivery status, once a manager allows it.

![Customer records](images/conversations/17-support-customer-records.png)

Lets the assistant look up a *verified* customer's own records (for example **Meetings and appointments**, **Your earlier
requests**, **Enquiry status**, **Orders and delivery**). It only reads, only for that customer, every lookup is recorded and
**every lookup is off until you switch it on**. Each card has **Allow the assistant to use this lookup**, **Details the
customer may be shown** (tick boxes), **Most records to show**, **Lookups allowed per day**, "Used today", **Send answers
without approval** (only for lookups that show money or order details) and **Save**. A **Recent lookups** table lists the
last lookups. *No switch was changed.*

### What happens next
While the assistant is off, or an inbox is set to **Off** or **Only helps my team**, no customer receives anything from the
assistant. With **Writes replies for my team to approve** the draft appears in the conversation for a person to approve.
Only **Replies by itself** can send without a person, and only if an admin allowed it and every safety check passes.

### Common problems
- **"The assistant knows nothing yet."** Add a source first.
- **Nothing is answered and everything is handed to a person.** The assistant is off, there are no ready passages (for
  example no published articles), or the question is on the blocked list.
- **The month's limit is reached** ("34 of 300"). Answers stop until next month or until the limit is raised.

### Good to know
Costs: each AI answer counts against the monthly number shown at the top. Web pages and uploaded documents are treated as
untrusted text.

---

## 4. Chat and channels

### What it is for
Where a manager adds a **channel** (website chat, email, WhatsApp, Facebook Messenger, Instagram, your own app, Telegram),
sets how the website chat bubble looks, and copies the one-line code for the website.

**Who uses it:** an administrator or manager.

**When you would use it**

- A company launches a new website and wants a chat bubble so visitors can ask questions while they browse.
- A sales rep's customers prefer WhatsApp, so a manager connects that number and all messages arrive in one Inbox.
- Before a campaign goes out, a manager presses **Send a test** to check the chat is ready.

### How to open it
Left menu → **Conversations** → **Chat and channels**.

### Screen tour
![Chat and channels](images/conversations/18-chat-and-channels.png)

1. **Add a channel** (top right).
2. **One card per channel** with its name, its kind (for example *Website chat*, *WhatsApp*) and a pill **On** (green) or
   **Off** (grey).
3. On each card: **Settings**, **Held messages** (website chat only; shows a number when messages are waiting) and
   **Send a test**.

### Tasks

**A. Add a channel**
1. Click **Add a channel**.
2. Under **What do you want to connect?** choose **Website chat**, **Email**, **WhatsApp**, **Facebook Messenger**,
   **Instagram**, **Your own app (API)** or **Telegram**. A grey line explains the choice.
3. Type **A name for this channel** (only your team sees it). For Email, Messenger, Instagram or WhatsApp a second list asks
   which account to use.
4. Click **Add**. If the name is empty, a red line says **Please fill in “A name for this channel”.**

![Add a channel](images/conversations/19-chat-add-channel.png)
![Add a channel without a name](images/conversations/19b-chat-add-channel-needs-name.png)

*I only opened and cancelled this dialog. I did not add a channel.*

**B. Change how the website chat looks (Settings on the website chat card)**

![Website chat settings](images/conversations/20-chat-website-settings.png)
![Website chat settings, lower part](images/conversations/20b-chat-website-settings-more.png)

| Label | What it does |
|---|---|
| The chat is on | Switch the chat on or off. |
| Websites that may show the chat | One address per line, like `https://www.example.com`. **The chat stays off until you add at least one.** |
| Chat title, Short line under the title, Welcome message | The words at the top of the chat. |
| Colour | Blue, indigo, purple, pink, red, orange, amber, green, teal or grey. |
| Side of the page | Right or Left. |
| Words on the chat button (optional) | Text next to the bubble. |
| Language | English or বাংলা. |
| Ask for name and phone first | Show a small form before the chat starts. |
| Email address | Do not ask / Ask, but not required / Required. |
| Privacy note visitors must accept (optional), Link to your privacy policy (optional) | Consent text and link. |
| Let visitors send a file | Allows attachments. Files are kept only in your Google Drive. |
| Ask visitors to prove they are a person | Never / Only when a message looks like spam / Before every visitor's first message. Uses Cloudflare Turnstile: you paste its **site key** and **secret key** (the secret is saved safely and never shown again). |
| When nobody is available | Show away message / Collect email / Hide. |
| Preview and embed code | A small preview of the bubble, then the one-line code to paste "just before the closing `</body>` tag of your website". **Copy** copies it. **Make a new key** gives a new code; the old code stops working (asks you to confirm). |
| Remove this channel (red link at the bottom) | Asks "Remove this channel?"; "Its past conversations stay in Conversations." |

The preview updates as you change the title, line, welcome message and colour. **Save** saves the settings; **Cancel** closes
without saving. *I did not save or change anything, did not press Make a new key, and did not press Remove.*

**C. Check held messages**
Click **Held messages** on the website chat card. Messages that "looked like spam" are kept here and were **not** added to
Conversations; the visitor was not told. You can **Approve** a real one or **Dismiss** (delete) the rest. With none waiting it
says **Nothing is waiting. Messages that look like spam will appear here.**

![Held messages](images/conversations/21-chat-held-messages.png)

**D. Send a test**
Click **Send a test**. For a website chat or a WhatsApp number this **sends nothing to anybody**: it only checks the channel.
- Website chat: **It works. The chat is ready. Open your website to see the bubble.**
  ![Send a test, website chat](images/conversations/22-chat-send-test.png)
- WhatsApp: **It works. The connection looks fine. Send a message to this account from your phone and it will appear in
  Conversations.**
  ![Send a test, WhatsApp](images/conversations/22b-chat-send-test-whatsapp.png)
- If something is wrong the box says **Not working yet** with the reason.
- For an *Email* channel the test sends a test email to **your own** address; for *Your own app (API)* it posts a signed
  test to your web address. Those two kinds do not exist on the sandbox, so they were *not tested*.

**E. WhatsApp card Settings**
Only **Name**, **Receive messages on this channel**, **Remove this channel**, **Cancel**, **Save**. Connecting or
reconnecting a number is done in **Conversation settings → WhatsApp**.

![WhatsApp channel settings](images/conversations/23-chat-whatsapp-settings.png)

### What happens next
New messages from a connected channel appear in the **Inbox**. Switching a channel **Off** stops new messages from arriving.
Removing a channel keeps its past conversations. The page also quietly creates an inbox for a connected WhatsApp number
when a manager opens it.

### Common problems
- **The bubble does not show on my website:** add the website address under **Websites that may show the chat** (the chat
  stays off until you do), and paste the embed code before `</body>`.
- **Not working yet** after **Send a test:** read the reason in the box; for WhatsApp, reconnect under Conversation
  settings → WhatsApp.

### Good to know
Telegram, API, Email, Messenger and Instagram channel settings were *not tested* because those channels are not set up on
the sandbox (the code shows: Telegram asks for a bot token from BotFather; API shows a key and a "Where we send your
replies" web address and a signing secret shown once).

---

## 5. Conversation settings

### What it is for
Guided pages for the people who run the support desk: inboxes, teams, labels, quick replies, macros, rules, working hours,
answer times, ratings, extra details, WhatsApp, personal alerts and data rules.

**Who uses it:** an administrator or manager. Header buttons: **Conversations** (goes to the Inbox) and **Reports**.

**When you would use it**

- A manager hires two people for billing and creates a Billing team so billing questions go straight to them.
- An owner promises customers an answer within 30 minutes and sets that as an answer time, so late conversations turn red.
- A support lead sets the office hours so customers outside those hours get the right expectation.

### How to open it
Left menu → **Conversations** → **Conversation settings**. Each section has its own address, for example
`conversation-settings/labels`.

### Screen tour
![Conversation settings, Inboxes](images/conversations/24-settings-inboxes.png)

The left list has 14 sections plus two shortcuts (**AI assistant** → Support assistant, **Chat and channels**). The right
side shows the open section with a short blue explanation, "N in the list", and **Add** where you can add records.
On a phone the list becomes a row you scroll sideways.

| Section | What it is for | Can add / edit / delete |
|---|---|---|
| Inboxes | How each channel's conversations are shared out. | Edit |
| People | Everyone who can work in Conversations, with their Online, Busy or Offline state. Roles are set elsewhere. | Read only |
| Teams | A group of people, for example Support or Billing. | Add, Edit, Delete |
| Labels | Short tags such as Billing or Urgent. | Add, Edit, Delete |
| Quick replies | Saved answers you insert by typing `/` and a short word. | Add, Edit, Delete |
| Macros | Several steps with one click. | Add, Edit, Delete |
| Automatic rules | Do something by itself when something happens. | Add, Edit, Delete |
| Working hours | When your team is available. | Add, Edit, Delete |
| Answer time | The time you promise to answer and to finish. | Add, Edit, Delete |
| Customer rating | Which inboxes ask customers to rate the help. | Change |
| Details about people | Extra details to keep (for example a customer number). | Add, Edit, Delete |
| WhatsApp | Connection status of your WhatsApp number. | Connect |
| My alerts | When *you* want to be told. Only for you. | Save |
| Data and privacy | How long things are kept. | Save |

### Inboxes

**What this is for:** an inbox is one place where customers reach you (website chat, email, WhatsApp). Here you choose how its conversations are shared out and how it behaves.

**When you would use it**

- A manager wants new website chats shared out evenly between three reps.
- A team wants to turn off an inbox for a week while they are away.

Click **Edit** on an inbox. Seven tabs:

![Inbox edit](images/conversations/25-settings-inbox-edit.png)

- **General:** **Name** (required), **This inbox is on**, **Usual language**, **Who can see its conversations** (everyone in
  the inbox / their own, their team's and unassigned / only their own; managers always see everything).
- **Sharing out:** **Share new conversations out** (No, people take them / Take turns / Give to the least busy person),
  **Most open conversations per person**, **Default team**.
- **People:** **People who work in this inbox**.
- **Working hours and answer time:** **Working hours**, **Answer time promise**.
- **Customer rating:** **Ask customers to rate the help they got**, **What to say when asking** (fixed text, never written by the AI).
- **AI assistant:** **What the AI assistant may do** (Nothing / Only help my team / Write drafts that a person approves /
  Reply by itself), **Message for after hours** (sent as written when nobody is working).
- **Files:** **Allow files and voice notes** (kept only in your Google Drive).

*I opened the tabs and cancelled; nothing was saved.*

### Teams

**What this is for:** groups of people who handle one kind of question, such as billing or sales.

**When you would use it**

- A company creates a Billing team so billing questions go to the right people.
- A manager adds a new hire to the Support team.

![Teams](images/conversations/26-settings-teams.png)

Click **Add**. Fields: **Team name** (required), **What the team does**, **Include this team when conversations are shared
out**, **People in this team** (tick boxes). **Save** with an empty name shows **Please fill in “Team name”.** I added
*MAN-conversations team* (0 people).

### Labels

**What this is for:** coloured tags you put on conversations so you can find and count them later.

**When you would use it**

- A rep tags every refund question with a Refund label to see how many there are.
- A manager adds an Urgent label so those conversations stand out.

![Labels](images/conversations/27-settings-labels.png)

Fields: **Label name** (required), **Colour** (Grey, Red, Orange, Amber, Green, Teal, Blue, Indigo, Purple, Pink),
**What it means**, **Show it in the menu on the left**. The list shows each label with a coloured tag and **Edit** and
**Delete**. I added *MAN-conversations label* (Blue). The label *needs-human* is made by the assistant for conversations
it handed over. *Delete was not pressed.*

### Quick replies

**What this is for:** saved answers you can insert with a short word instead of typing the same text again.

**When you would use it**

- A rep types a short word to send the standard delivery times answer.
- A manager writes one friendly greeting so everyone sounds the same.

![Quick replies](images/conversations/29-settings-quick-replies.png)

Fields: **Short word** (required), **Name** (required), **The reply** (required; you can use `{{contact.name}}`,
`{{agent.name}}` and `{{conversation.id}}`), **Language** (Any, English, বাংলা), **Who can use it** (Everyone on the team /
Only me), **Only in this inbox**. The short word may use only **lowercase letters, numbers, `-` and `_` (up to 32)**. Typing
`bad word!` gives a red message with that rule and nothing is saved. I added *MAN-conversations reply* with the short word
`man-conv`; in a conversation you type `/man-conv`.

### Macros

**What this is for:** one click that does several steps at once, such as adding a label and assigning a team.

**When you would use it**

- A rep handles a billing question with one click that labels it and hands it to the Billing team.
- A manager makes a macro that labels, assigns and snoozes a conversation waiting on a customer.

![Add a macro](images/conversations/34-settings-macros-add.png)

![The macro list with the sample macro](images/conversations/48-settings-macros-list.png)

Fields: **Name**, **Who can use it** (Everyone on the team / Only me) and **Steps** (**Add a step**). Example in the help
text: "add the Billing label, assign to Billing, and snooze". *Form opened and cancelled; none saved.*

### Automatic rules

**What this is for:** rules that act by themselves when something happens, so nobody has to do the routine work.

**When you would use it**

- Whenever a message mentions "refund", the Billing label is added automatically.
- A late conversation is given to a manager without anyone noticing it first.

![Add a rule](images/conversations/33-settings-rules-add.png)

![The rule list with the sample rule](images/conversations/49-settings-rules-list.png)

![Editing a saved rule: conditions and steps](images/conversations/53-settings-rule-edit.png)

Fields: **Name**, **This rule is on**, **When** (A new conversation starts / A conversation changes / A message arrives / A
conversation is reopened / The answer is late / Nobody has written for a while), **Only in this inbox**, **The conditions**
(All of them must be true / Any one is enough), **Conditions** (**Add a condition**: for example *Channel is …*) and **Then
do** (**Add a step**: for example *Assign to a person*). Rules can only use the listed steps. *Opened and cancelled; none
saved.*

### Working hours

**What this is for:** the days and times your team is available.

**When you would use it**

- A shop is open Monday to Friday, 9 to 5, and says so.
- A manager adds a public holiday so the late-answer timer does not run.

![Add working hours](images/conversations/30-settings-hours-add.png)

![The working hours list with the sample hours](images/conversations/50-settings-hours-list.png)

Fields: **Name**, **Time zone** (starts with this computer's time zone; for example `Asia/Dhaka`), **Days** (**Add a day**
with times) and **Days off (one date per line, like 2026-12-16)**. *Not saved.*

### Answer time

**What this is for:** the time you promise to give a first answer and to finish.

**When you would use it**

- An owner promises a first answer within 30 minutes during office hours.
- A manager wants conversations that are running late to turn red so they get attention.

![Add an answer time](images/conversations/31-settings-answer-time-add.png)

![The answer time list with the sample promise](images/conversations/51-settings-answer-time-list.png)

Fields: **Name**, **Answer within (minutes)**, **Finish within (minutes)**, **Count only working hours**, **Only for this
priority** (Any, Low, Medium, High, Urgent), **Warn when this much time has gone (%)**. "The list shows a timer and turns red
when you are late." *Not saved.*

### Customer rating

**What this is for:** asking customers how happy they were after a conversation.

**When you would use it**

- A manager asks website chat customers to rate the chat once it is resolved.
- A team lead compares ratings month to month to see if service is improving.

![Customer rating](images/conversations/35-settings-customer-rating.png)

Each inbox shows **Does not ask** or the message, and **Change**. **Change** opens a small box with **Ask customers to rate
the help they got** and **What to say when asking**.

![Change rating setting](images/conversations/35b-settings-customer-rating-change.png)

### Details about people

**What this is for:** extra facts you want to keep about a person or a conversation, such as a customer number.

**When you would use it**

- A rep wants every contact to carry the customer number from the accounting system.
- A manager wants to ask visitors for an order number before the chat starts.

![Add a detail](images/conversations/32-settings-details-add.png)

![The details list with the sample detail](images/conversations/52-settings-details-list.png)

Fields: **Belongs to** (A person / A conversation), **Short name** (small letters, numbers and `_`), **Name people see**,
**Kind of detail** (Text, Number, Date, Choose from a list, Yes or no), **The choices (one per line)** and **Ask for it before
a website chat starts**. *Not saved.*

### WhatsApp

**What this is for:** connect your own WhatsApp number so customers can write to you there.

**When you would use it**

- A company whose customers prefer WhatsApp wants those messages in the same Inbox as everything else.
- An owner checks whether the number is connected before a campaign.

![WhatsApp](images/conversations/36-settings-whatsapp.png)

Says "Not connected. Connect your own WhatsApp number to chat with customers here." and a reminder that **Meta charges you
directly** (add your own payment method in WhatsApp Manager). **Connect WhatsApp** goes to the channels connection page.
*Not pressed.* (On this sandbox the Inbox list shows a WhatsApp inbox even though this page says "Not connected": see
CV-021.)

### My alerts

**What this is for:** choose when you want to be told, only for you.

**When you would use it**

- A rep wants a ping when a conversation is given to them but not for every new one.
- A manager wants a daily summary by email.

![My alerts](images/conversations/37-settings-my-alerts.png)

Tick when you want to be told: **A conversation is given to me**, **A teammate mentions me in a note**, **A new
conversation arrives in my inbox**, **Answer time is running out**, **Send me a daily summary by email**. **Save** applies only
to you. *Not saved (it is the owner's own setting).*

### Data and privacy

**What this is for:** how long conversations are kept, and how to remove or download one person's data.

**When you would use it**

- A company decides to keep resolved conversations for 24 months and then remove them.
- A customer asks to have their data deleted and the manager finds out how.

![Data and privacy](images/conversations/38-settings-data-and-privacy.png)

**Keep resolved conversations for (months)**: after that time a resolved conversation is hidden and 14 days later removed for
good; **0 keeps everything** (the sandbox shows 24). Fixed periods are shown: website visitors who never wrote 90 days, AI
answer records 12 months, customer ratings 24 months. **What the next clean-up would do** shows counts, all 0 here. **Save**
changes the shared setting (*not pressed*). **Remove or download a person's data**: open the conversation, then in the
details on the right choose **Download their data** or **Delete**; **Go to Conversations** takes you there.

### Common problems
- **Please fill in “…”.** A required field (marked `*`) is empty.
- A section shows the wrong list after a mistyped address: see CV-016 in the earlier test list; the real addresses are
  `inboxes, people, teams, labels, canned, macros, rules, hours, sla, csat, attrs, whatsapp, notify, data`.

### Good to know
Managers always see every conversation whatever the visibility setting. Deleting a team, label, quick reply or rule is
immediate; *Delete was never pressed in this test.* The inbox form's tab row is cut off on narrow windows ("AI assist…"):
scroll sideways (CV-022).

---

## 6. Conversation reports

### What it is for
Shows how quickly your team answers and how happy customers are, in plain numbers and simple bars.

**Who uses it:** managers; users and viewers can read it.

**When you would use it**

- A manager checks at the end of the week how fast the team answered and whether customers were happy.
- An owner compares this month with last month before deciding whether to hire another support person.
- A team lead looks at the busiest hours to plan who is online when.

### How to open it
Left menu → **Conversations** → **Conversation reports**. Or **Reports** on the Conversation settings page.

### Screen tour
![Conversation reports](images/conversations/39-reports.png)
![The whole report](images/conversations/39b-reports-full.png)

1. **Time range buttons:** **Last 7 days**, **Last 30 days** (the one selected at first), **Last 90 days**.
2. **From** and **To** date boxes and **Show** for your own range.
3. **Download as a spreadsheet** (managers only). *Not pressed: it downloads a file.*
4. **Six numbers:** **Conversations** (started in this time), **Resolved** (finished), **Time to first answer** and **Time to
   finish** (the "typical (middle) value"), **Answered in time** (a share of conversations, "–" when no answer-time promise
   exists), **Customer rating** (and the number of ratings).
5. **Conversations per day** (each bar is one day), **Customer rating over time** ("No customer ratings yet in this time."
   when empty), **Busiest hours** (each bar is one hour, 00:00 to 23:00, with the busiest named under it).
6. **Who and what:** tabs **By person**, **By team**, **By label**, **By channel**, each with **Name, Conversations,
   Resolved, Time to first answer, Time to finish**. "Not set" means unassigned.
7. **AI assistant:** **Answered**, **Passed to a person**, **Resolved by itself**, **Drafts approved**, **Cost** ("–" when
   the assistant has done nothing in this time).

### Task: look at a custom period
1. Pick the **From** and **To** dates, then click **Show**. The buttons stop being highlighted.
2. If **From** is after **To**, a red line says **Please choose a start date that is before the end date.** and the numbers
   stay as they were.

![Date error](images/conversations/40-reports-date-error.png)

### What happens next
Nothing is sent or changed: the page only reads. The numbers are for the signed-in person's company only.

### Common problems
- Everything shows "–": no conversations in the chosen period, or no ratings or answer-time promise set up yet.
- If the numbers cannot be loaded the page is built to show a message with **Try again** (not seen during the test).

### Good to know
On the sandbox, the 7-, 30- and 90-day views gave the same numbers (6 conversations, 2 resolved) because all test
conversations are recent. The date boxes are stacked full width on a wide screen (CV-010).

---

## 7. The website chat as a visitor sees it

**What this is for:** to show you what your customer sees, so you can check the chat before sharing it. The chat is also a plain page you can send as a link.

**When you would use it**

- A manager wants to see the chat as a visitor does before adding it to the company website.
- A rep wants to send a customer a link that opens the chat directly.
- Someone wants to check how the chat looks on a phone.


Every website chat has a public page `/chat/<key>` (the same chat, full page, usable as a link to share) and a bubble that
the embed code adds to your own website. I opened the page in a private browser window (no sign-in) and **did not send a
message**.

![Visitor chat, desktop](images/conversations/41-visitor-chat-page.png)
![Visitor chat, phone](images/conversations/42-visitor-chat-phone.png)

The visitor sees the **chat title** in the chosen colour, the **welcome message** (empty on the sandbox because none is
set), a box **Write a message…**, a **Send** button and an **Email me this chat** link. With **Ask for name and phone first**
on, a small form comes first. Any message the visitor sends appears in the **Inbox** as a new conversation on that inbox.

A wrong or switched-off key shows a plain error page ("Server Error – 404: There was an error building this page"),
which is not friendly (CV-014). *Not tested:* sending a message, **Email me this chat**, file upload, the spam check, the
bubble on an outside website (it needs a website that is in the allowed list).

---

## 8. Phone width (390 px)

**What this is for:** many staff and customers use a phone, so this section records how the five pages behave on a small screen.

**When you would use it**

- A manager answering from a phone on the road wants to know what works there.
- A tester wants to confirm nothing breaks on a narrow screen.


I checked the five pages at 390 px width. They work: menus collapse, tables scroll inside their cards and nothing makes the
whole page scroll sideways.

| Help Center | Conversation settings | Conversation reports |
|---|---|---|
| ![](images/conversations/43-mobile-help-center.png) | ![](images/conversations/44-mobile-conversation-settings.png) | ![](images/conversations/45-mobile-conversation-reports.png) |

| Chat and channels | Support assistant |
|---|---|
| ![](images/conversations/46-mobile-chat-and-channels.png) | ![](images/conversations/47-mobile-support-assistant.png) |

The blue **Conversations** bubble floats over the bottom-left of every page (it opens the Inbox) and can cover content (CV-015).

---

## Keyboard and general behaviour (tested)
- **Esc** closes every dialog (tested on all dialogs of this chapter). The page code also keeps Tab inside an open dialog and returns focus to the button that opened it (read in the code, not separately tested).
- Missing-field messages appear inside the form, in red, without a pop-up.
- No console errors or failed requests appeared on any of the five pages or in any dialog during the test.
