# Lead source analytics, cost and failure observability (Lead Agent sprint LA3)

Status: built 2026-12-14, unit-tested without a bench; not yet run on a real bench (CI's migrate job is the first real run).
Closes analysis.md section 4 ranks 14 and 15, and section 6 risk 4.

## 1. Usage is reserved before the provider call (risk 4)

`discovery/runner.py` used to read the remaining quota, call the provider, and only then write the ledger row. A Company at
its limit could still cost one query's worth of provider spend, and two jobs could both pass the check.

Now, for every planned search:

1. `usage.reserve_up_to(company, "Discovery Result", row.max_results)` writes a ledger row for what is still allowed
   (`min(asked, remaining)`), or returns `(None, 0)` and the job stops with `quota_exceeded` **without calling the provider**.
2. The transaction is committed (so other jobs see the reservation) and the provider is asked for at most the granted number.
3. `usage.release(row, granted, used)` keeps only what came back (rows the policy dropped still count: the provider
   returned them). A failed search, or a crash inside the call, releases everything.

Remaining limit: the check and the insert are two statements, so two workers at the same instant can both reserve against the
last few units (at most `max_concurrent_jobs` queries over). A row lock on the Company's `Sales Agent Settings` would close
it; it is not done here because the concurrency per Company is 1 by default.

## 2. Yield and cost

`api_v1_leadstats.get_overview(days, by)` (GET, any Sales Agent role, Company resolved on the server) returns one row per
**source** (connector type; Smart Sources counts as one) or per **campaign**:

| Column | Meaning |
|---|---|
| searches / requests | finished searches; requests = searches + retries |
| leads found | prospects created in the period (Company's own) |
| duplicates, duplicate rate | duplicates the jobs skipped / results returned |
| can be contacted | `contactability = Contactable`, with rate |
| qualified, approved | `qualification_status = Qualified`, `review_status = Approved` |
| deals won | prospects whose CRM lead has a deal in a Won status |
| cost, per lead, per qualified | estimate, see below |

**Cost is an estimate**: provider requests of the Company's own jobs times a unit cost per request. Unit costs are read from
site config `rsa_provider_unit_costs`, for example `{"brave": 0.005, "google_places": 0.032, "multi_source": 0.04}`; a key may be
a billing family (`providers/routing.py` `FAMILIES`) or a connector type. A source with no unit cost shows a dash, never
zero, and the totals row also shows a dash when any part is unknown. The platform vendor edits site config, not tenants.
We did not add a Platform Settings table because that needs a shared DocType change (see "Needs from the lead").

Per-query yield: `get_queries(campaign)` lists the campaign's current planned searches with `results`, and flags searches
that ran and found nothing. The plan is rebuilt for every run, so history older than the current plan is not kept per query;
the per-query created/duplicate split would need two fields on `Sales Planned Query`.

## 3. Failures

* **Dead letters**: a planned search that stays `Failed` after three tries. The runner now writes one audit line
  (`discovery_query_failed`, summary `row|code|message`) with the source's own reason. `list_failed_queries()` lists them;
  `retry_query(campaign, row)` (POST, needs write on the campaign and an active subscription) puts that one search back to
  `Planned` and queues the campaign. Any other searches still `Planned` run in the same job.
* **Circuit breaker** (`leadstats/breaker.py`): per provider family, kept in the site cache so every worker shares it.
  Five failed searches in a row open it for 15 minutes; the next run fails fast with `provider_paused`
  (rows stay `Planned`, nothing lost, no quota used); after the cooldown one trial search goes through, and success closes it.
  Our own limits (`not_permitted`, `provider_budget`, `quota_exceeded`) never count against a provider.
* **Yield-drop alert**: a source whose average over its previous (up to 10) completed jobs is at least 5 results, and whose
  latest completed job returned 0, raises `yield_drop_<source>` for that Company.
* `observability/alerts.py` has `evaluate_leads()` (pure) and `_lead_alerts()` called from the scheduled `check()`:
  `source_paused_<provider>` (platform), `yield_drop_<source>` and `lead_dead_letters` (threshold `lead_dead_letters`, default 10,
  per Company). Alerts carry counts and source names only.

## 4. Screen

Sales Analytics has two tabs: **Overview** (unchanged) and **Source Analytics**: totals, a by-source/by-campaign switch,
attention notes (paused source, yield drop, failed searches), the yield table and the failed-searches table with
"Try again". Plain language; Bangla strings are in `translations/leadstats_bn.csv` (to be merged into `bn.csv`).

## 5. Security

* Every read filters by the session's Company; no endpoint accepts a company; retry checks `write` on the campaign.
* Responses hold counts, rates and estimated money. No tokens, keys, URLs from providers or lead contact details.
  The failure reason is the connector's own message (already shown on the job); it is HTML-escaped on screen.
* The breaker is platform-wide by design (provider keys are the vendor's); a tenant cannot open or close it.

## 6. Needs from the lead (shared files)

* `translations/bn.csv`: merge `translations/leadstats_bn.csv` (it was not appended because `bn.csv` has other sessions' edits).
* Optional: `Sales Planned Query.created_count / duplicate_count / error_code` for per-query yield and a stored failure reason;
  Platform Settings `provider_unit_costs` table so the vendor can edit unit costs in the UI instead of site config.
* No patch or migration is required for this sprint (no DocType changed). `hooks.py` already schedules `alerts.check`.

## 7. Source quality and "worth keeping" (LA-ANA)

`api_v1_leadstats.get_source_quality(days)` (GET, Sales Agent role, Company from the session, counts only) returns one row
per source (connector type) from `leadstats/sourcequality.py` (pure) and `report.source_quality_report`:

| Column | Meaning |
|---|---|
| found | prospects created in the period, not counting ones merged into another |
| approved / rejected | `review_status` Approved / Rejected |
| duplicates | prospects merged into another plus duplicates the discovery jobs skipped |
| valid email / has phone | `email_status = Valid` with an email / a phone number is stored (only counts leave the server) |
| approval rate | approved / (approved + rejected); a dash when nothing was reviewed |
| units, units per approved | Sales Usage Ledger `Discovery Result` units for the period, traced job -> campaign -> connector type; per approved lead. Units, never currency. A dash when there are no ledger rows or no approved lead |
| verdict | plain sentence per source. Fewer than 20 found: "Too few leads to judge yet". Then none reviewed: say so. Otherwise approval rate 50% or more "Worth keeping" (each sentence ends with "(N of M)", approved of reviewed), 20% to under 50% "Mixed", below 20% "Not worth keeping at the moment" |

Shown as a card on the Source Analytics tab. Bangla: `translations/leadana_bn.csv` (to be merged into `bn.csv` by the lead).
