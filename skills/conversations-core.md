# Conversations core (services, permissions, API)

How the support desk's server side is shaped, so the next change keeps it. Sprint CA1. Detail: `docs/conversation-agent/ca1-notes.md`.

## Layers
`api_v1_conversations*.py` translate and answer (`{ok, data|error}`) → `conversations/service.py` and friends do the work →
pure modules (`permissions` core, `assignment`, `rules` matching, `sla`, `hours`, `reports` maths, `csat.skip_reason`) hold the rules.
Business code never talks to a provider; channels sit behind `messages._adapter`.

## Rules that must hold
1. No endpoint takes a Company. `_company()` reads the session; each endpoint starts with `@_require_role("<action>")`, and the
   service re-checks person, Company and conversation (`service.authorize`, `service.own`).
2. One visibility rule: `permissions.visibility_groups`. Lists, counts, realtime and `changes_since` all use it; add a role or mode
   there and extend `tests/test_conv_permissions.py`.
3. Page by a cursor on `(time, name)`: query strictly older rows, then equal-time rows with a smaller name. A `<=` query that is
   filtered afterwards loses rows when many share a timestamp.
4. A later step of intake (SLA, rules, assignment, notify, realtime, assistant) runs in `_safe`: it may fail, the stored message may not.
5. Anything an agent or rule writes to a customer goes through `agents.policy.decide` and is Queued or "Pending approval";
   only a person's own reply is its own approval. `deliver` re-checks suppression and the kill switch.
6. Private notes: `private=1`, never delivered, never shown to a Viewer. No message body or token in logs or audit detail (ids only).
7. Uniqueness lives in code under `service._company_lock`, never in a unique index on `company`.
8. Dates: stored as site-time naive; pure code uses aware UTC (`service.to_site`, `as_utc`, `iso`).
9. CSV export: text starting with `= + - @`, tab or return gets a leading quote (`reports.csv_rows`).

## Testing without a bench
`tests/conv_ca1_support.py` is a small in-memory `frappe` (`World().standard_site().install()`; `addCleanup(world.uninstall)`).
It sets app modules aside and imports them afresh per test so patches never leak. It proves logic, not MariaDB: CI's migrate
job still has to run. Pure tables (assignment, SLA, hours, rules, permissions) need no fake.

## Lessons
- A fake that is too forgiving hides real bugs: the paging bug above was found only because the test used rows with equal times.
- Modules patched in one test leak into the next unless removed from `sys.modules` and from the parent package attribute.
- The static security tests read call names: an endpoint must call `_company()` and a `_require_role(...)` decorator itself,
  not only through a helper.
10. A delivery marks the row "Sending" (and commits) before the channel is called. A row found "Sending" is never sent again by
    a rerun; older than 5 minutes it becomes Failed with a plain message. Pass `idempotency_key` only to adapters whose `send` takes it.
11. Files in a reply: the browser announces (`request_attachment_upload`), sends the bytes (`upload_attachment`, request body,
    needs the `X-Frappe-CSRF-Token` header), then confirms. The server keeps the token and the stored Drive id in the cache;
    `send_reply` trusts only those records, never the name, type or size the browser repeats. Bytes go straight to Drive.
12. Consent changes only through `attributes.record_consent` (audited, never `Given` over `Withdrawn` unless a person does it in code,
    and the desk button only offers "Withdrawn"). STOP / UNSUBSCRIBE as a whole message withdraws consent.
13. Retention: `retention.preview_expired` is the dry run; show it before an admin lowers the months.

## More lessons (2026-12-15)
- A screen written against a guessed server shape silently showed nothing (contact panel `contact`/`consent` were grouped, the
  screen read them flat). Browser QA on the sandbox is the only check for that; keep one flattening function per payload.
- A function another module calls by name (`storage.service.upload_inbound_attachment`) can be missing and still pass every
  test that fakes the caller. Grep for callers of any `getattr(module, "name")` seam before calling a feature done.
- Static tests name reads by prefix (`get_`, `list_`, `export_`, ...): a download endpoint is `get_attachment`, not `download_...`.

- Every automatic message (assistant, rule, **survey**) re-checks the Company kill switch in `messages.deliver`, not only when it is queued: the switch can be turned on while a message waits for a worker.

- WhatsApp (WA2): delivery receipts reach the thread through `conversations/wa_status.py` (forward-only, Company from the
  WhatsApp account, plain failure sentences). A closed 24-hour window refuses free text; approved templates come from
  `providers/whatsapp_templates.py` and go out through `messages.queue_template` (needs `Sales Chat Message.template_json`).
