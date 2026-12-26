# Data skills for the Support assistant

Read-only, allowlisted lookups of **the current contact's own records** (meetings, earlier requests, enquiry status, orders,
invoices and payment status). Code: `conversations/assistant/data_registry.py` (what exists), `data_guard.py` (pure checks),
`data_skills.py` (pipeline and Frappe backend), graph step `data_step` in `graph.py`, policy in `policy.py`.

## Flow
`guard` → **`data_step`** → `retrieve` → `generate` → `verify` → `decide` → `record`.

1. Rule check (`wants_own_records`): only a message with a possessive ("my", আমার) and a record word ("order", "invoice",
   "appointment"…) can start a lookup. General questions never touch identity checks or cost a model call.
2. Identity (`Identity`, resolved on the server from the conversation): the Sales Prospect of this conversation, verified by
   the channel (WhatsApp, Messenger, Instagram, Telegram, Email, SMS) or by a confirmed prospect (`confirmed_at`). An
   anonymous website visitor is **not** verified. Unverified or no contact → plain hand-over `data_unverified`, **before any
   model call**; never another person's data. (A "please verify" prompt is a follow-up; it needs outbound text and the
   Company's approved wording.)
3. The model (`support-data-pick`) sees only the catalogue of the Company's enabled skills and returns a skill name plus
   arguments. Arguments are validated by a pydantic model with `extra="forbid"`: a Company, user, table, filter or contact in
   the arguments is refused (`data_bad_args`), not ignored. Values are closed enums or a short reference pattern.
4. `build_query`: the first two filters are always the Company and the contact's key; registry-forced filters (docstatus,
   not deleted) follow; arguments only **narrow**. Fields are the registry allowlist, narrowed (never widened) by the
   Company's `Conv Data Skill Field` rows. Row cap (≤ 5), per-value and total size caps, `frappe.get_all` only, no SQL strings.
5. Caps: 3 lookups per conversation per day, `daily_cap` per skill per Company (default 200, counted from audit rows). The
   model call goes through the support meter (`reserve`), so the monthly AI limit also applies. Kill switch: the graph
   `guard` blocks before this step.
6. Result → one `Passage` ("From your records: …", `ref_doctype` "Data Skill"), first in the list, quoted as a DATA block by
   the `support-data-answer` skill. `verify` requires the answer to **cite it**, rejects invented figures/links, then the
   deterministic note "(From your records.)" / "(আপনার রেকর্ড থেকে।)" is appended.
7. Empty, failed, denied or over-cap lookups hand over: `data_empty`, `data_failed`, `data_unverified`, `data_rate_limited`
   (plain team-facing texts in `policy.REASONS`).
8. Money skills (`my_orders`, `my_invoices`) are `sensitive`: an Auto reply inbox still produces a **draft for approval**
   (`decide` marks the facts sensitive; `apply_data_policy` is a second guard that can only make a decision stricter).
   A Company can switch this off per skill: **Send answers without approval** on the skill's `Conv Data Skill` row (`auto_send`,
   default off). It only removes the sensitive-data draft; the inbox must still be Auto reply, `auto_reply_enabled` on, the contact
   verified, the channel allowed and the time inside business hours (D5), and a message about price, discounts or contract terms
   (the `pricing` topic) stays a draft. Every change of the box is audited (`data_skill_config`).

## Reported problems (after-sale)

`aftersale.py`, run by the answer job (`usage.run_for_message`) on every channel. Fixed English and Bangla phrase rules find a
refund, billing, complaint, delivery or faulty-item report. It opens a CRM Task (a ToDo when there is no lead) and turns the
answer into a hand-over (`customer_problem`), so no model text is sent. Limits: one task per kind per conversation a day, three
in all. Blocked contacts and conversations a person already holds are skipped. Where the assistant is silent for another
reason (kill switch, WhatsApp auto replies off) the task is opened and nothing is sent. An inbox with the assistant **Off**
never runs the job, so no task is opened there; the message is still in the Inbox.

## Audit
Every attempt (not "none") writes one `Conv Audit Event` named `data_skill:<skill>`: outcome, reason code, row count and
argument **names** only. No values, no message text. Changes to the switch write `data_skill_config` / `data_skill_removed`.
The Conv AI Answer row gets `data:<skill>:<status>` in `decision_reason`.

## Per-Company switch (default OFF)
`Conv Data Skill` (Company, skill, enabled, auto_send, max_rows, daily_cap, child table `Conv Data Skill Field`) is installed in
the app. No row = off. Rows are written only by the Desk screen below (through the DocType controller, which validates the
lookup and details and audits every change).

## Desk screen: Support assistant > Customer records
A tab on the Support assistant page (plain English and Bangla; strings in `translations/bn.csv`).
- Per lookup: on/off, the details the customer may be shown (tick boxes), most records, lookups per day, today's use.
- "Send answers without approval" (default off, warning text). Turning it on needs a Company admin (`enable_auto_reply`) and the
  typed phrase `SEND WITHOUT APPROVAL`; managers can only turn it off. Switching a lookup off also drops it.
- Test box: a question alone shows which lookup it would use, whether it is on and which details it could show; reads no
  record. With a conversation (the person must be allowed to see it) it runs the real lookup read-only for that
  conversation's own verified contact and shows the records and whether the answer would wait for approval. Audited as
  `data_skill_test` (ids and codes only) and does not use up the customer's daily allowance.
- Recent lookups (audit view, `data_admin.recent_lookups`, API `list_data_lookups` GET, read = `reply`): the last 30 lookups of
  the Company, real and test-box runs (marked "Test"), each with when, lookup, result (found / nothing / not allowed / could
  not be done, with the plain reason), record count and conversation. Only ids, codes and counts are read from the audit;
  no value and no argument is shown. Empty and error states are plain sentences, and a failed load offers "Try again".
  Bangla for the new strings: `translations/conv_ca8_bn.csv` (lead merges into `bn.csv`).
- API (`api_v1_conversations_data.py`): `list_data_skills` (GET), `list_data_lookups` (GET), `save_data_skill` (POST), `try_data_question` (POST, AI
  limit). No function takes a Company, a user or a table; the Company is the signed-in person's. Logic and rights are in
  `assistant/data_admin.py` (read = `reply`, change/test = `manage_assistant`, auto send = `enable_auto_reply`).
- Tests: `tests/test_conv_dataskills_admin.py` (tenant isolation, allow-list, roles, test box) and
  `tests/test_conv_dataskills_matrix.py` (every registered lookup: unverified and keyless contacts refused, Company and contact
  first in every query, another Company gets only its own scope, hostile arguments and hostile record text, audit view)
  on top of the guard and graph tests.
- Metrics: `observability/metrics.py` now registers the `conversations` section (`conversation_snapshot`, Company-scoped).

## WhatsApp contact to ERP customer, and the side panel (WA5)
- **Who is the customer.** Only a verified contact who has not opted out, and only through an address the channel itself
  proves (`identity_proof.py`): on **WhatsApp** the sending number (every incoming message, and the number the reply goes to);
  on **Email** the contact's address, only when every incoming message came from it (the reply goes there, so a forged
  sender gets nothing back). Website, Messenger, Instagram, Telegram and API prove no email or phone, so orders and invoices
  there always go to a person. An email or phone that was typed into a form, imported or merged onto the contact is never used.
  The ERP customer is found by `Customer.email_id` or by phone (the last 10 digits of `Customer.mobile_no` and of the phones
  of linked Contacts; a phone under 7 digits matches nobody). `data_guard.pick_customer`: exactly one distinct customer is
  used; two customers are **ambiguous** and nobody is chosen.
- **Hand-over.** Opted out (`do_not_contact`), ambiguous, or verified with no matching customer: no query runs, no model call
  for the lookup when the contact is blocked, and the audit row holds the code `opted_out`, `ambiguous` or `data_no_contact`.
  The assistant then answers from sources or hands over to a person ("a person will check").
- **Company.** Customers are not per Company in ERPNext, so the Company is enforced by the first query filter
  (`Sales Order.company`); the same customer id in another Company returns only that Company's own orders.
- **Side panel API** `api_v1_conversations_data.get_contact_orders(conversation)` (GET, rate limited, `reply` right on that
  conversation, a conversation of another Company is "not found"). Returns `{status: ok|empty|denied, message, orders[]}`, at most
  10 orders, newest first, submitted orders only: `order` (the link name), `date`, `status`, `delivery`, `delivered_percent`,
  `currency`, `total`. No address, cost or note: the fields are the `my_orders` allowlist. It reads through the same
  `build_query` as the assistant. It does not depend on the assistant's switch (a person reads it, nothing is sent). One audit
  row `data_skill_panel` per read (ids, codes and counts). The side panel links an order as `/desk/sales-order/<order>`.
- Tests: `tests/test_conv_dataskills_wa5.py`.

## Notes for the lead
- Contract note: `Passage.ref_doctype == "Data Skill"` can appear in `AssistantAnswer.citations`; the widget must not link it.
- Migration: none beyond the DocTypes already installed (no new field or patch in this phase).

## Adding a skill
Built in: add a `DataSkill` to `BUILTIN_SKILLS` (fields allowlist, owner key, Company field, forced filters, closed args)
and add tests. `registry_problems()` rejects secret/note/cost/margin-like fields. `Conv Data Skill.skill` is a Data field
checked on save against the merged registry (built-in plus extension skills), so there is no option list to edit.

From another app (for example `rai_commerce_agent`): list a function in `hooks.py`

    sales_agent_data_skills = ["my_app.data_skills.skills"]

The function takes no arguments and returns `list[DataSkill]` (`reckon_sales_agent.conversations.assistant.data_registry`).
The registry reads the hook lazily on first use and caches it per process. A path that does not import, a function that
raises, an entry that is not a `DataSkill`, or a name already taken (built-in names always win) is logged and skipped.
Owner kinds (`DataSkill.owner`):

| owner | key | filters (in this order) |
|---|---|---|
| `prospect` / `crm_lead` / `erp_customer` | the id resolved on the server | Company, `owner_field = key`, forced, args |
| `prospect_phone` | the verified contact's phone, last 10 digits (fewer than 7 digits: denied) | Company, `owner_field = last10`, forced, args |
| `company` | none (catalogue facts) | Company only, forced, args |

For `prospect_phone`, `owner_field` must be a column the extension keeps normalised to the last 10 digits. Every
non-`company` owner still needs a verified contact; a `company` skill has no contact key.

## Not verified without a bench or a real model
`frappe.get_all` filter operators (`is not set`, `in`, `not in`) and the `Customer.email_id` match for `erp_customer`
(ERPNext is optional; without it the money skills stay unavailable); real model picks; the DocTypes migrate; the CRM Lead
`rsa_company` filter. Verification of identity for website visitors depends on `Sales Prospect.confirmed_at` being set by
the (future) verify flow.


## Catalogue skills (owner `company`)

A skill whose owner is `company` holds the Company's own public facts (for example a shop's products). It needs no "my" wording and no verified contact, so a question such as "Do you have X?" reaches it, even from an anonymous visitor. Only `company` skills are offered in that case; skills that belong to a contact still need "my order" wording and a verified contact. If the catalogue has nothing or fails on an ordinary question, the assistant carries on with the help articles instead of handing over for a data reason. Price words still keep the answer a draft (the `pricing` topic).

A catalogue skill can declare `like_args` (argument, field): the argument becomes a "contains" filter on that field (a name search). Wildcard characters from the model are removed, and the Company filter is always applied first.
