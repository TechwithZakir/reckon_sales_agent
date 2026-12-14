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
