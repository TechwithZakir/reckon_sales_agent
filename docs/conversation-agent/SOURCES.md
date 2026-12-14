# Conversation Agent: upstream source register (Chatwoot)

Feeds `THIRD_PARTY_SOURCE_REGISTER.md` and `THIRD_PARTY_NOTICES.md` (the lead adds the entry in section 7 there). Written for the owner decision of
2026-12-14: **no Chatwoot commercial licence; we may read, port and adapt the MIT-licensed core; we never use `enterprise/`.**

| Item | Value |
|---|---|
| Upstream | https://github.com/chatwoot/chatwoot |
| Branch / commit pinned | `develop` at **`f2f360b04947dfc5005644cadec5d7f674633f52`** (committer date 2026-12-11T08:47:44Z) |
| Verified on | 2026-12-14, by reading the files at that commit through the GitHub API (no clone) |
| Upstream package version | `4.20.3` (`package.json`, `"license": "MIT"`) |

Always pin to this SHA unless the lead records a newer one here. Porting from a different commit needs a new row in section 5.

## 1. What the licence files say (verified, not assumed)

1. **`LICENSE` (root).** "Copyright (c) 2017-2026 Chatwoot Inc." Three rules: (a) everything under `enterprise/` "is licensed under the
   license defined in `enterprise/LICENSE`"; (b) third-party components keep their own licences; (c) "Content outside of the above mentioned
   directories or restrictions above is available under the **MIT Expat** license". Standard MIT text follows (use, copy, modify, merge,
   publish, distribute, sublicense, sell; the copyright and permission notice must be kept in all copies or substantial portions).
2. **`enterprise/LICENSE`.** "The Chatwoot Enterprise license". Production use requires the Chatwoot Subscription Terms or a valid
   Enterprise licence for the right number of seats; modifications belong to Chatwoot; copying and modifying for **development and testing**
   only is free; "it is forbidden to copy, merge, publish, distribute, sublicense, and/or sell the Software". Our product is production
   software, so **nothing from `enterprise/` may be used, ported or derived from.**
3. **`package.json`** states `"license": "MIT"` for the project (consistent with the root file).
4. Only two licence files were found by repository search: `LICENSE` and `enterprise/LICENSE`. **No per-file Enterprise header was found
   outside `enterprise/`** by search, but the search API cannot prove a negative for every file. Therefore the port-time check in section 3 (step 3)
   is mandatory.
5. The licences say nothing about **trademarks, logos or brand artwork**. MIT does not grant trademark rights. We use none.

Nothing contradicts the owner's premise (core = MIT, `enterprise/` = commercial). Two practical findings change the plan; they are in section 2.

## 2. Where the line really is (verified by directory listings at the pinned SHA)

`enterprise/` contains `app/` (actions, builders, controllers, dispatchers, drops, fields, finders, helpers, jobs, listeners, mailers, models,
policies, presenters, services, validators, views), `config/`, `lib/`, `tasks_railtie.rb`, `LICENSE`. Names seen (names only; **no enterprise file
content was read** by us at any time):

| Feature | In MIT core? | Evidence (directory or file names) |
|---|---|---|
| Conversations, messages, notes, mentions, participants, contacts, inboxes, inbox members | **Core (MIT)** | `app/models/{conversation,message,note,mention,conversation_participant,contact,contact_inbox,inbox,inbox_member}.rb` |
| Labels, teams, team members, canned responses, macros, folders, custom filters, custom attribute definitions | **Core** | `app/models/{label,team,team_member,canned_response,macro,folder,custom_filter,custom_attribute_definition}.rb` |
| Automation rules | **Core** | `app/models/automation_rule*.rb`, `app/services/automation_rules/{action_service,condition_validation_service,conditions_filter_service}.rb` |
| Auto-assignment (round robin) | **Core** | `app/services/auto_assignment/{assignment_service,agent_assignment_service,inbox_round_robin_service,rate_limiter,round_robin_selector}.rb`, `app/models/{assignment_policy,inbox_assignment_policy}.rb` |
| Business hours | **Core** | `app/models/working_hour.rb` |
| CSAT | **Core** | `app/models/csat_survey_response.rb`, `app/services/csat_survey_service.rb`, `app/javascript/survey/` |
| Notifications, reporting events, reports | **Core** | `app/models/{notification,notification_setting,reporting_event,reporting_events_rollup}.rb`, `app/services/{notification,reports,reporting_events}/` |
| Channels: website widget, email (imap, mailbox), WhatsApp, Telegram, Facebook, Instagram, Twilio, SMS, Line, TikTok, Twitter | **Core** | `app/models/channel/`, `app/services/{widget,email,imap,mailbox,whatsapp,telegram,facebook,instagram,twilio,sms,line,tiktok,twitter,social_channels}/` |
| Widget loader and widget UI, public survey | **Core** | `app/javascript/{sdk,widget,survey}/` |
| Help center: portals, categories, articles | **Core** | `app/models/{portal,category,article,related_category,kbase}.rb`, `app/services/articles/`, `app/javascript/portal/` |
| **SLA** (policy, applied SLA, events, services) | **ENTERPRISE** | `enterprise/app/models/{sla_policy,applied_sla,sla_event}.rb`, `enterprise/app/services/sla/` |
| **Agent capacity** (capacity policy, inbox capacity limit) | **ENTERPRISE** | `enterprise/app/models/{agent_capacity_policy,inbox_capacity_limit}.rb` |
| **Custom roles**, SAML, voice/calls | **ENTERPRISE** | `enterprise/app/models/{custom_role,account_saml_settings,call}.rb`, `enterprise/app/services/{saml,voice}/` |
| **Conversation outcome, conversation monitors** | **ENTERPRISE** | `enterprise/app/models/{conversation_outcome}.rb`, `.../conversation_monitors/` |
| **Captain** back end: assistants, documents, scenarios, custom tools, MCP servers/tools, FAQ suggestions, responses, agent sessions, reports | **ENTERPRISE** | `enterprise/app/models/captain/*`, `captain_inbox.rb`, `enterprise/app/services/captain/`, `enterprise/lib/captain/{prompts,tools,prompt_renderer,prompt_filters,response_schema,handoff_response_schema,conversation_completion_service,...}` |
| **Copilot** back end (threads, messages, runs, tool calls, review findings) | **ENTERPRISE** | `enterprise/app/models/copilot_*`, `enterprise/lib/captain/copilot/` |
| **Article embeddings** (semantic help search) | **ENTERPRISE** | `enterprise/app/models/article_embedding.rb` |
| Captain/Copilot **front end** (Vue pages and components) | **MIT by location only**: files sit under `app/javascript/dashboard/{routes/dashboard/captain,routes/dashboard/settings/captain,components-next/captain}` (outside `enterprise/`, no licence file or header found). They are screens for the enterprise back end and carry paywall/feature-flag logic. | see rule R4 |
| Captain **client hooks** in core: `app/services/captain/{automation_condition_service,conversation_classifier_service,conversation_transcript,customer_context,jev_client}.rb`, `lib/integrations/captain/processor_service.rb`, `lib/integrations/openai/{key_validator.rb,openai_prompts}` | **MIT by location only** (same reasoning) | see rule R4 |

Consequences for our plan: **SLA, agent capacity, the AI assistant (knowledge, retrieval, handoff, auto-resolve, copilot), article semantic search,
custom roles, outcome tracking are clean-room** (built from the public feature descriptions in `research.md` and our own design only). Everything else
in the table may be ported under the MIT notice.

## 3. Rules

- **R1. Allowed:** read, port and adapt files **outside `enterprise/`** whose path appears in section 4 for the sprint, keeping the MIT notice and
  Chatwoot's copyright (section 6), and recording the file in section 5 **before** it is committed.
- **R2. Forbidden, always:** reading, copying, porting, translating or paraphrasing anything under `enterprise/`, or any file that carries the
  Enterprise licence header. Not for "inspiration". Core files contain hook lines such as `prepend_mod_with(...)`/`Enterprise::...`:
  port the core behaviour only; **do not guess at what the enterprise hook does**, and do not open the file it points to.
- **R3. Clean-room features** (section 4 "clean-room" lines): built by engineers who work only from `research.md`, `design.md` and the public product
  descriptions. Enterprise code is never opened for them, so there is nothing to contaminate them.
- **R4. Captain-adjacent files that are MIT only by location** (front-end screens, the five core Captain services, the OpenAI prompt files): **not
  ported** by default. They are thin clients of enterprise functionality and their prompt text is the product's most commercial asset, so the safe
  and chosen course is to write our own. Using them needs a recorded decision by the owner (open question S1).
- **R5. Port-time checklist** (every file, no exceptions):
  1. Path is not under `enterprise/` and is listed in section 4 for this sprint.
  2. Open the file's first 30 lines: no Enterprise or other licence header. If there is one, stop and ask the lead.
  3. Search the file for references to enterprise-only models (names in section 2 marked ENTERPRISE) and remove that behaviour; do not copy it.
  4. Note any third-party code, data or asset inside it (e.g. a bundled font, icon, JSON dataset): leave it out unless its own licence is in the allowlist.
  5. Add the header comment (section 6) to the ported file; add a row to section 5 (source path, commit, target path, what changed).
  6. Port to **our idioms** (Python/Frappe, query builder, our contracts, plain JS). Ruby/Vue code is a source of logic, not a file to transliterate line by line;
     keep notice as required for substantial portions.
  7. Tests are written by us (do not port Chatwoot specs without the same register entry).
- **R6. How to read upstream safely:** use the GitHub file API or a **sparse clone that excludes `enterprise/`**:
  `git clone --filter=blob:none --no-checkout https://github.com/chatwoot/chatwoot cw-mit && cd cw-mit && git sparse-checkout set --no-cone "/*" "!/enterprise/" && git checkout f2f360b04947dfc5005644cadec5d7f674633f52`
  (clone into a scratch folder outside this repo; never copy its tree in).
- **R7. No branding.** No Chatwoot name, logo, wordmark, screenshots, illustrations, empty-state art, avatars (including the `@chatwoot/captain-avatar` package),
  UI strings/translations (`config/locales`, `app/javascript/**/i18n`), help text or documentation text. Our product, assistant and UI wording are ours (decision D1).
  The word "Chatwoot" appears only in this register, `research.md` and attribution headers/notices.
- **R8. Icons and third-party assets.** `package.json` pulls Iconify icon sets (Fluent, Material Symbols, Lucide, Phosphor, Remix, Teenyicons, Logos) and `flag-icons`.
  Their licences are **not verified by us here** (they vary, some require attribution, "logos" are other companies' trademarks). Default: we use our own SVG icons.
  An icon set is added only through the normal dependency licence check (`scripts/license_check.py`, source register) with its own entry. Chatwoot's other
  npm packages (`@chatwoot/utils`, `prosemirror-schema`, `jumpbar`, `pico-search`, `natural-date`, `viz`) are separate repositories with licences we have not
  verified: not used.
- **R9. Security review.** Ported code is not trusted: it goes through the same review and tests as our own (design 8.2 controls override anything upstream does).
- **R10. Licence compatibility.** This app is proprietary (`THIRD_PARTY_SOURCE_REGISTER.md`); MIT permits that provided the notice is preserved. Anything that
  would require copyleft (AGPL/GPL) is still forbidden without a legal decision.

## 4. What each sprint may port from, and what must be clean-room

Directory-level paths were verified at the pinned SHA; individual file names inside a directory must be confirmed by the engineer at port time (R5.1).

### CA1 Core desk
**May port (MIT core):** `app/models/{conversation,message,note,mention,conversation_participant,label,team,team_member,canned_response,macro,folder,custom_filter,custom_attribute_definition,automation_rule,working_hour,csat_survey_response,notification,notification_setting,reporting_event,assignment_policy,inbox_assignment_policy,inbox_member}.rb`; `app/services/{auto_assignment,automation_rules,macros,labels,filters,conversations,messages,notification,reports,reporting_events,message_templates}/`, `app/services/{action_service,filter_service,csat_survey_service}.rb`. Use for: lifecycle and status rules, filter and condition operators, round-robin selection and its rate limiter, automation condition evaluation and action set, macro execution, canned-response lookup, business-hours maths, CSAT request rules, report calculations.
**Clean-room:** SLA policy, deadlines, breach events (enterprise: `sla_*`, `applied_sla`); agent capacity limits; custom roles; conversation outcomes; assistant-driven auto-resolve; anything about "monitors".
Do **not** port database schema or migrations (`db/`): our data model is `design.md` section 4.

### CA2 Inbox UI
**May port (MIT core, adapt to plain JS and our CSS):** interaction logic only from `app/javascript/dashboard/` (conversation list sorting and filtering helpers, message grouping, keyboard shortcut definitions, composer helpers such as canned-response `/` trigger and mention parsing, date grouping), and `app/javascript/design-system/` tokens as a *reading* reference only. No Tailwind classes, no Vue templates, no CSS copied: the owner's visual concept (design 6.1) is built with **our own CSS and icons**.
**Clean-room:** Captain/Copilot panels (R4), SLA countdown logic (use our own pure functions), the dashboard's analytics/telemetry code (we ship none).

### CA3 Channels and widget
**May port (MIT core):** `app/javascript/sdk/` (loader, iframe helper, bubble, cookie handling: adapt to our iframe design and `postMessage` origin checks), `app/javascript/widget/` (chat UI logic, pre-chat form, message polling/rendering, attachment handling: adapt, drop their websocket auth), `app/javascript/survey/` (CSAT page logic); `app/models/channel/`; `app/services/{widget,email,imap,mailbox,whatsapp,telegram,facebook,instagram,twilio,sms,line,social_channels}/` for **payload parsing, threading rules (email In-Reply-To/References handling), template and window rules, outbound request shapes**. Telegram becomes a real adapter from the MIT `app/services/telegram/` if the owner approves D8.
**Clean-room:** anything in `enterprise/app/services/{whatsapp,twilio,voice,cloudflare}` (voice/calls, extra provider features); our token/session/CSP/abuse model (design 8.2) is our own design, ported widget code must be reconciled to it; no upstream cookie or websocket-token scheme is reused.

### CA4 Help Center and assistant
**May port (MIT core):** `app/models/{portal,category,article,related_category,kbase}.rb`, `app/services/articles/`, `app/javascript/portal/` (public portal behaviour), article slug, locale and category-ordering logic; search is ours (pure lexical per design 9.4).
**Clean-room (enterprise or R4):** the whole assistant: knowledge ingestion, document/FAQ handling, retrieval and **semantic/embedding search** (`article_embedding`), prompts, scenarios, guardrails, handoff, completion/auto-resolve, copilot, custom tools/MCP, response reviews, assistant reports. The Captain-adjacent core files and prompt text (R4) are not ported. Prompts are written fresh from our requirements and kept as data.

### CA5 QA and operations
Ports nothing. Adds the guard test (section 8) and keeps this register consistent.

## 5. Port log (fill in before committing each ported file)

| Upstream path | Commit | Licence area | Our target file | Modifications | Sprint | Recorded by / date |
|---|---|---|---|---|---|---|
| _none yet_ | | | | | | |

Rules: one row per upstream file; several upstream files merged into one target are separate rows with the same target.

## 6. Attribution text

**Header comment for every ported or substantially derived file** (Python `#`, JS `//`, adapt the comment syntax):

```
Portions of this file are derived from Chatwoot (https://github.com/chatwoot/chatwoot), file <upstream path> at commit <sha>,
Copyright (c) 2017-2026 Chatwoot Inc., used under the MIT licence (full text in THIRD_PARTY_NOTICES.md).
Modified by Reckon Technologies Ltd: <one line>.
```

## 7. Entry for `THIRD_PARTY_NOTICES.md` (lead to add) and the register

Replace "None yet." with:

```
### Chatwoot (MIT Expat)

Source: https://github.com/chatwoot/chatwoot at commit f2f360b04947dfc5005644cadec5d7f674633f52 (files outside the enterprise/ directory only)
Used in: see docs/conversation-agent/SOURCES.md section 5 (each file carries a header comment naming its upstream file)
Modified: yes (ported from Ruby/Vue to Python/Frappe and plain JavaScript and adapted; see SOURCES.md)
Copyright: Copyright (c) 2017-2026 Chatwoot Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.

Chatwoot is a trademark of Chatwoot Inc. No trademark licence is granted or implied; this product is not affiliated with or endorsed by Chatwoot Inc.
```

Register row for `THIRD_PARTY_SOURCE_REGISTER.md`: "Chatwoot (MIT core only) | Logic and widget/portal behaviour for Conversations | Per-file register in docs/conversation-agent/SOURCES.md; `enterprise/` is never used; SLA, capacity, the AI assistant and semantic search are clean-room".

## 8. Guard test (CA5)

`tests/test_conv_sources_guard.py` fails the build if: (a) a file contains the header phrase "derived from Chatwoot" but is not listed in section 5; (b) a section 5 row names a path starting with `enterprise/`; (c) shipped UI, widget, www or translation files contain the strings "chatwoot" or "captain" (this folder, `THIRD_PARTY_NOTICES.md` and the register are exempt); (d) a ported file lacks the header.

## 9. Open questions for the owner

- **S1.** Captain-adjacent files that are MIT by location only (R4): confirm we do **not** port them (recommended), or allow reading the five core service files and the Captain Vue screens, accepting the risk that Chatwoot treats them as part of the Enterprise feature.
- **S2.** A lawyer's read of the root licence clause "content outside the above mentioned directories ... is MIT" for Captain front-end files (depends on S1).
- **S3.** Whether to also verify per-file headers with a full sparse clone before CA1 starts (recommended: lead does this once and records the result here).
