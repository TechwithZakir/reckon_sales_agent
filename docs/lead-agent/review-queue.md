# Review queue v2 (Lead Agent sprint LA6)

Page `page/sales_review` (Prospect Review). Server: `api_v1_leadqueue.py`; pure helpers: `leadqueue/filters.py`
(filter cleaning, Frappe filters, sorting, paging) and `leadqueue/explain.py` (score drawer, not-in-CRM reasons).
Tests: `tests/test_leadqueue_filters.py` (pure), `tests/test_leadqueue_api.py` (fake Frappe: two Companies).
The old `api.review_queue` and `api.review_prospects` still work; the page no longer uses them.

## Screen
Tabs: To review / Put aside / Approved / Rejected (each with a count under the current filters), All, **Approved but not in the CRM**,
**Skipped records**. Filter bar, sort, saved views, 50 rows a page with "x-y of total", row ticks that survive paging (max 200), a bulk bar,
a result box, the score drawer ("Why this score") and the duplicate compare dialog. All data is escaped; Bangla rows are in `translations/bn.csv`.

## API (all GET read, POST write; Company from the session, never an argument; rate limited)
| Function | Does |
|---|---|
| `get_queue(filters, sort, page)` | `{rows, total, page, page_size, capped, counts}` |
| `get_filter_options()` | this Company's source types, cities, industries, campaigns, lists of specific people, team, `can_approve` |
| `bulk_action(action, prospects, options)` | per-row `{name, ok, message}`, `done`, `failed` |
| `get_score_explanation(prospect)` | fit, buying signal, evidence, deal chance, reachability, stored `explanation` and `unknowns`, evidence report |
| `get_duplicate_pair(prospect, other)` | both records side by side, `same` fields, `can_merge` |
| `get_not_in_crm(page)` | approved prospects without a CRM lead, each with `reason {code, text, action}` |
| `get_skipped_log()` | `available: false` (see below) |
| `list_views`, `save_view`, `delete_view` | saved filters + sort, per user (max 20, user default `rsa_review_views`) |

Merge preview, merge and undo are the LA4 calls in `api_v1_leadmerge.py` (`get_merge_preview`, `merge_prospect`, `get_last_merge`, `undo_merge`);
the page calls them directly after `get_duplicate_pair`. See `entity-resolution.md`.

## Filters
`review_status` (default Pending, empty = all), `qualification` (incl. Not scored), `source_type` (places, extension, import ...), `city`, `industry`
(contains), `q` (name contains), `campaign` (member of a Sales Campaign), `discovery_campaign`, `score_min/max` (fit), `identity_min`, `has_email`,
`has_phone`, `duplicate` (yes/no), `email_status`, `phone_status`. Unknown keys and bad values are dropped (a forged `company` is ignored).
Merged records (`merged_into`) never show. Sort keys map to fixed ORDER BY strings; anything else becomes "best".
The email / phone **check** is computed from the data (LA1), so those two filters read up to 3000 matching rows, filter in Python, then page; `capped`
says when more existed, and the per-status tab counts are left out in that mode.

## Bulk actions
Rows are loaded with `get_tenant_doc(..., "write")` and the Company is compared again; another Company's row answers "Not found." One row's failure
rolls back that row (savepoint) and never stops the others. Unexpected errors are logged and shown as a generic sentence (no internals).
| Action | Needs | Runs through |
|---|---|---|
| approve, reject | approver role + write | `crm_sync.review` (approve also `sync_to_crm`; the field policy still blocks Places names until the website confirms them) |
| defer | Sales Agent role + write | `crm_sync.review` |
| research | role + write + subscription | `jobs.enqueue_research` (the worker re-checks) |
| tag | role + write | `campaigns.tag_service.add_tags` (fires tag automations) |
| assign | approver; owner must be an active member of this Company | `agents.ownership.reassign` |
| campaign | approver; campaign of this Company, Draft or Pending Approval, not a pilot | Sales Campaign Member with `campaigns.engine.eligibility` (Active or Ineligible + reason), same key as the engine so no duplicates |
| list | approver; audience of this Company of type Specific people | appends a member row and saves |
| sync (not-in-CRM tab) | approver | `crm_sync.sync_to_crm` |
Nothing here sends a message; campaign messages still need their own approval.

## Approved but not in the CRM
Reasons: `merged`, `name_restricted` (source terms keep the business name only temporarily: research the website), `contact_restricted`, `not_synced`
(try again). It uses `crm_sync._syncable`, the same rule the sync uses.

## Skipped records log: needs a DocType change
`discovery/runner.run_discovery` drops records that match an exclude word (`targeting.excluded`) or are outside the market (`targeting.foreign_business`)
with `continue`, before anything is stored, and `Sales Discovery Job` has no skipped counter. So there is nothing to list. Proposed (lead-owned, not added):
a `Sales Discovery Skip` DocType (`company`, `job`, `campaign`, `reason` Select excluded/foreign/no name, `business_name`, `city`, `source_key`, `detail`,
`creation`), written by the runner at the two `continue` sites (capped, say 200 per job) and a `skipped_count` Int on the job. Then `get_skipped_log`
returns rows filtered by Company and the tab shows them. Until then the tab says so in plain language.

## Security
Company from `current_company()`; list filters start with the Company and go through `get_list`; every bulk row is permission checked and Company compared;
saved views store only validated filter values; responses hold names, scores and plain text, no tokens, URLs with secrets or provider details; the page builds
all HTML through `escape_html`. Approve-type actions need an approver role (stricter than the old `review_prospects`, which only needed write permission).

## Migration
None. (A skipped-records DocType is proposed above, not built.)
