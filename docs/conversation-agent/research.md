# Conversation Agent: Chatwoot research and licence position (Sprint CA0)

Status: research for owner approval. Licence rule updated 2026-12-14 for the owner's decision (port MIT core, never `enterprise/`); the register is `SOURCES.md`. Reviewed on **2026-12-14**. Nothing here is code. Written in our own words.

## 1. What was reviewed, and what was not

| Source | Result |
|---|---|
| `github.com/chatwoot/chatwoot`, branch `develop`, root `LICENSE` | Read in full. |
| `enterprise/LICENSE` | Read in full. |
| `enterprise/` folder listing | Directory and file **names** only (`enterprise/app/{models,services}`, `enterprise/lib/captain`, `enterprise/lib`), to learn which features live there. **No enterprise source file was opened.** |
| Core listings (`app/models`, `app/services`, `app/javascript`, `lib/integrations`), `package.json`, one core Captain Vue file | Read through the GitHub API at the pinned commit, to draw the MIT/enterprise line (`SOURCES.md` section 2). |
| `README.md` | Read (rendered). |
| Chatwoot user guide, `www.chatwoot.com/hc/user-guide/articles/...` | Five articles read: automation rules, Captain introduction, website live chat settings, WhatsApp channel setup, Help Center setup. The guide index (`chatwoot.help`) timed out twice, so the rest of the guide was **not** fetched. |
| `chatwoot.com/docs/` landing page | Read. |

Commit reviewed: **`f2f360b04947dfc5005644cadec5d7f674633f52`** (`develop`, "chore(deps): bump ssrf_filter to 1.6.0 (#16929)"),
committer date **2026-12-11T08:47:44Z**, read from the GitHub commits API on 2026-12-14.

Coverage rule for the rest of this file: sections 3 and 4 mark each feature as **[read]** (taken from a page above) or
**[general]** (common knowledge of how shared-inbox products of this kind behave, not verified against Chatwoot's pages).
Every **[general]** item is a behaviour to confirm against our own product intent, not a claim about Chatwoot. Nothing
in our design depends on matching Chatwoot's exact behaviour.

## 2. Licence situation (exact)

### 2.1 What the files say

1. **Root `LICENSE`.** Starts "Copyright (c) 2017-2026 Chatwoot Inc." It is a multi-part licence: "Portions of this
   software are licensed as follows".
   - Everything that is not carved out is under the **MIT Expat** licence (standard MIT text).
   - "All content that resides under the `enterprise/` directory of this repository, if that directory exists, is
     licensed under the license defined in `enterprise/LICENSE`."
   - Third-party components keep their own licences.
   - No other directory is carved out.
2. **`enterprise/LICENSE`** ("The Chatwoot Enterprise license"). Copyright Chatwoot Inc 2017-2026.
   - Production use needs agreement to Chatwoot's Subscription Terms of Service or a valid Enterprise licence for the
     right number of user seats.
   - Copying and modifying for **development and testing** is allowed without a subscription.
   - It is "forbidden to copy, merge, publish, distribute, sublicense, and/or sell the Software".
3. **README.** The footer says "Released under the MIT License". The README names "Captain, AI Agent for Support" but makes
   **no statement about which licence covers Captain**, and does not mention the enterprise folder.

### 2.2 What this means (verified 2026-12-14 against the files at the pinned commit)

| Part of the Chatwoot repository | Licence | Our use |
|---|---|---|
| Code outside `enterprise/` (models, services, widget, portal, channels, automation, assignment, CSAT, reports, help center) | MIT Expat, "Copyright (c) 2017-2026 Chatwoot Inc." | **May be read, ported and adapted**, with the MIT notice and copyright kept. |
| Everything under `enterprise/` (`app`, `config`, `lib`) | Chatwoot Enterprise licence: production use needs a subscription; copying, publishing, distributing forbidden | **Never read, copied, ported or paraphrased.** |
| **SLA, agent capacity, custom roles, conversation outcomes and monitors, voice/calls, SAML** | In `enterprise/` | **Clean-room.** |
| **Captain and Copilot back end** (assistants, documents, scenarios, tools, MCP, FAQ suggestions, prompts, schemas, completion/auto-resolve, copilot threads) and **semantic help search** (`article_embedding`) | In `enterprise/` | **Clean-room.** |
| Captain front-end screens (`app/javascript/dashboard/**/captain`), five Captain "client" services in `app/services/captain/`, `lib/integrations/captain`, `lib/integrations/openai` (prompts) | Outside `enterprise/`, so MIT **by location** only; no licence header found | **Not ported by default** (owner question S1 in `SOURCES.md`): they are thin clients of enterprise features. |
| Brand: name, logos, `@chatwoot/captain-avatar`, illustrations, UI strings, translations, help text | Not licensed by either file (MIT grants no trademark rights) | **Never used.** |
| Icon sets and other third-party assets (Iconify sets, flag icons, fonts) | Their own licences, not verified by us | **Not used**; we use our own SVG. |
| Chatwoot's separate npm packages (`@chatwoot/utils` etc.) | Not verified | **Not used.** |

The README and `package.json` agree with the root file (`"license": "MIT"`); the README is silent about Captain's licence, which is why Captain was
checked in the tree: its back end is entirely in `enterprise/`.

### 2.3 The rule for this project (replaces the earlier "copy nothing" rule, per the owner's decision of 2026-12-14)

> No Chatwoot commercial licence is bought. We **may read, port and adapt MIT-licensed core code** into our Python/Frappe and plain JavaScript,
> keeping the MIT notice and Chatwoot's copyright. We **never** read, copy or port anything under `enterprise/` or any file that carries the
> Enterprise licence. Enterprise-only features are rebuilt **clean-room** from the public feature description alone. We copy no Chatwoot
> branding, artwork, UI text or third-party assets.

The operating rules (R1 to R10), the port-time checklist, the per-sprint allow-list of upstream paths, the port log and the attribution and
notice text are in **`SOURCES.md`**. Summary:

1. Allowed sources are listed per sprint in `SOURCES.md` section 4. Anything not listed is not ported.
2. Every ported file gets a header comment and a row in the port log **before** it is committed; the lead adds the MIT notice to `THIRD_PARTY_NOTICES.md`.
3. Read upstream through the file API or a sparse clone that **excludes `enterprise/`**; never open enterprise files "just to look".
4. Clean-room features (SLA, capacity, the whole AI assistant, semantic search, custom roles) are specified in our docs, and implemented from them.
5. Our own names, UI words and icons everywhere (decision D1). No "Chatwoot" or "Captain" in code, UI, assets, or customer docs. Attribution headers and notices are the only exception.
6. Ported code gets the same review, tests and security rules as ours; our design (widget security, tenancy, policy) overrides upstream behaviour.
7. CA5 adds a guard test (`SOURCES.md` section 8).

What this session (CA0) actually read: licence files, directory listings (names only, including `enterprise/` names), five public user-guide
articles, two Captain-adjacent file lists and one core Vue file header region. **No enterprise file content was read.** All design in
`design.md` was written from product behaviour and our own needs.

### 2.4 Why this is safe

- **MIT code outside `enterprise/` is expressly licensed for this** (use, copy, modify, merge, publish, distribute, sublicense, sell). The only duty is to keep the
  copyright and permission notice. A proprietary product may include it.
- **The enterprise licence is respected by never touching it.** It forbids copying and distributing the Software; it does not claim the idea of an SLA
  or an AI support agent. Because we do not read or derive from that code, our clean-room builds are independent works made from public descriptions.
- **Location is the licence boundary** under Chatwoot's root licence ("content outside the above mentioned directories ... is MIT"). We add a
  per-file header check at port time because a search cannot prove no other file carries a restriction, and we keep Captain-adjacent MIT-by-location files out by default.
- **Trademarks are not covered by MIT**, so we use none and claim no affiliation (notice text in `SOURCES.md` section 7).
- **Third-party material inside the repo** keeps its own licence; we copy none of it unless it passes our dependency licence check.
- Residual risk: low to moderate, mainly the Captain-by-location files (hence S1/S2) and our reading of "enterprise-header files". This is a project position, not legal advice; the owner may want a lawyer to confirm S2 and the marketing wording in D1.

## 3. Feature notes (our words)

Each row: what the feature does for a business user, source tag, and what we take as our requirement.

| Feature | What it is | Tag | Our requirement |
|---|---|---|---|
| Inbox and conversation list | One list of all customer conversations; tabs for "mine", "unassigned", "all"; filters; counts | [general] | Section 6 of `design.md`: three-pane page, Mine/Unassigned/All. |
| Conversation status | Open, pending (waiting on someone), snoozed until a time, resolved | [general]; WhatsApp page and automation page confirm "open" re-opens snoozed, resolved and pending | Four statuses: Open, Pending, Snoozed, Resolved. |
| Priority | Low, medium, high, urgent | [general] | Same four plus None. |
| Filters and folders | Saved filter combinations shown as folders | [general] | "Saved views" per user, shareable by managers. |
| Labels | Short tags on conversations (and contacts) | [general] | Own Label DocType, colour, Bangla-safe names. |
| Teams | Groups of agents; a conversation can be assigned to a team and/or a person | [general] | Team and Team Member DocTypes. |
| Multiple agents on an inbox | Only agents added to an inbox see it; admin must add themselves | [read] live-chat page | Inbox membership, with Company admin able to see all. |
| Auto-assignment | Round-robin or load-based to available agents; toggle per inbox | [read] (toggle in Collaborators tab), method [general] | Reuse `pick_agent` idea; add availability and capacity. |
| Canned responses | Saved replies inserted by typing a short code | [general] | Short code starting with `/`, shared or personal. |
| Macros | One click that runs several actions (reply, label, assign, resolve) | [general] | Macro DocType with ordered action list. |
| Automation rules | Event + conditions (AND/OR) + actions. Events: conversation created, updated, message created, conversation re-opened. Actions: assign agent/team, label, email team or transcript, mute, snooze, resolve, webhook, send message or attachment. Can be paused, cloned. | [read] | Conversation Rule DocType, same shape in our own schema, a **closed list** of actions, no free code. |
| Custom attributes | Extra fields on contacts and conversations, usable in rules, pre-chat form and filters | [read] pre-chat page; [general] rest | Attribute definitions per Company, stored as JSON values. |
| Contacts | A person record, many conversations, notes, merge, segments | [general] | Link to existing `Sales Prospect` and CRM Lead/Contact; no second contact store (section 4 of `design.md`). |
| Website live chat | Settings: site name and domain, colour, welcome heading and tagline, greeting message, email prompt, pre-chat form (name, email, phone plus custom attributes), business hours and off-hours message, CSAT on resolve, agents who receive it, embed snippet, live preview. Browser support: modern evergreen browsers (Safari 14.1+, Chrome 57+, Firefox 52+, Edge 16+). | [read] | Widget Config DocType and settings page; widget supports the last two major versions of evergreen browsers (our choice, not copied). |
| Email channel | Mail to a support address becomes a conversation; replies go by email, threaded | [general] | Extend `email_threads.py`. |
| WhatsApp | Shared inbox over one WhatsApp Business number; templates needed to start or reply after 24 hours; CSAT can be asked later; Meta and the connection provider charge separately; three connection methods (embedded sign-up, Cloud API, a reseller) | [read] | We already integrate WhatsApp through the existing providers (`providers/whatchimp.py`, Twilio, WhatsApp Cloud paths); no new vendor. |
| Facebook, Instagram, Telegram | Page and account messages in the shared inbox; Telegram via a bot | [general] | Facebook and Instagram exist (`api_channels.meta_webhook`). Telegram: documented stub (section 8). |
| API channel | A programmatic inbox so other systems post messages and receive webhooks | [general] | Public API channel with Company API key (CA3). |
| Help center | Portals with logo, name, slug, optional custom domain; categories (name, slug, description); articles written in an editor, assigned category and author, previewed, published; locales, search, SEO controls; hide from search engines | [read] basics; locales/search/SEO [general] | Section 9 of `design.md`. |
| AI support agent ("Captain") | An assistant answers customers in connected inboxes using knowledge from website pages, PDFs and FAQs; hands off to the team; admins set guardrails, guidelines, scenarios, audience and schedule, and custom lookup tools; a copilot helps agents summarise, draft and look things up; memories save customer details as contact notes; helper actions rephrase, summarise, suggest reply, translate, transcribe audio, suggest labels. Admins edit assistants; agents can test in a playground and review FAQ suggestions. While it handles a chat, the "we are away" style messages are suppressed unless it hands off. Credits are metered by plan. Auto-resolve is **not** described in the pages read. | [read] | Section 10 of `design.md`. Auto-resolve design is ours, [general]. |
| Reports | Conversation volume, first response time, resolution time, agent and label breakdowns, CSAT report | [general] | Section 12. |
| CSAT | Short satisfaction survey (rating plus comment) after resolve, per inbox toggle | [read] toggle; [general] rest | CSAT DocType and a public one-click page. |
| Business hours | Per inbox weekly hours, time zone, off-hours message | [read] | Business Hours DocType. |
| Agent availability | Online, busy, offline; auto-assignment respects it | [general] | Agent Availability DocType. |
| Notifications | Assignment, mention, new message, SLA breach by email, in-app and push | [general] | Reuse Frappe Notification Log plus realtime. |
| SLA | Policy with first-response and resolution targets, applied by rule, with breach flags | [general] (the guide lists a "Service Level Agreements" article that was not fetched) | SLA Policy DocType. |

## 4. Ideas we deliberately do **not** take

- Free-form scripting inside rules and macros (a security and tenancy risk). Closed action list only.
- Customer-visible "powered by" branding on the widget.
- Per-agent seat billing logic. Our metering is the Company's AI quota (`usage.py`).
- Any behaviour where the AI replies with no policy check. Our AI follows `agents/policy.py` (design section 10).

## 5. Follow-up research before each sprint (cheap, behaviour only)

CA1: SLA, availability and notification behaviour. CA2: filters, folders, contact panel. CA3: Telegram bot and Instagram
limits (these come from Telegram and Meta documentation, not Chatwoot). CA4: help-center SEO, locale handling.
Use public user-guide pages or the platforms' own API documentation; never source files.
