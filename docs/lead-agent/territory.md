# Territory and category campaigns (Lead Agent LA5)

Pure planner pieces; no Frappe imports except the thin API files.

## Files
- `discovery/gazetteer.py`: places (Bangladesh divisions > districts > busy areas, with Bangla names; 29 country presets
  with major cities), 25 business categories, `resolve_place`, `expand_places`, `sub_areas`, `country_code`.
- `discovery/data/`: plain Python data (`bangladesh.py`, `world.py`, `categories.py`). Python rather than JSON so it ships
  with the package without `package-data` changes in `pyproject.toml`.
- `discovery/planner.py`: `spread_plan` splits broad places when needed; `saturation_followups` for a capped search.
- `discovery/targeting.py`: `market_country_code(targeting)`, `market_country_label`, optional `categories` in `search_terms`.
- `api_territory.py`: `territory_catalog` and `split_place` (read-only reference data, signed-in users).
- `page/lead_finder`: country, place and business-type pickers on "Who to find".

## Splitting
Places Text Search returns at most 60 results per query (`PROVIDER_RESULT_CAP`). `spread_plan` asks: can the keyword x place
pairs supply the run's budget at 60 each? If not, the broadest splittable place is replaced by its parts (division > districts,
district > areas, country > cities) until there are enough, at most 40 places. Areas are listed busiest first. Unknown places are
never invented. The plan stays within `target_count`, `per_query_limit`, `max_results_per_job` and `MAX_QUERIES` (50), and
`plan_cursor` keeps walking the same deterministic pair list (same inputs give the same order). Each `PlannedQuery.split_from`
names the broader place it came from. Preview rows (`preview_plan`, `preview_targeting`) add `location_bn`, `location_kind`
and `split_from`.

## At run time (needs the runner, owned by the lead)
`saturation_followups(keyword, location, found)` returns smaller-area searches when one search returned 60 results. The runner can
call it after a search and append the results to the plan (bounded by the job budget). Not wired yet.

## Market country
`market_country_code(targeting)` returns the ISO code: the locations' `country` when they agree, else the country of the places
named, else `BD`. A stated country the gazetteer does not know gives `""`, so callers use their own default. Use it for phone
region handling instead of assuming Bangladesh. It does not replace `market_country()` (lowercase name) used by the foreign-business check.

## Categories
Each category has English and Bangla keyword sets and Google place types (`category_terms`, `place_types_for`, `find_category`).
The picker adds the keywords to the profile's keywords; the AI planner is told the market country and the known keyword sets.

## Needs from the lead
- `api_studio.save_targeting` hardcodes `country: "Bangladesh"` on location rows; it should keep the `country` the page now sends
  (match it with `gazetteer.country_code`). `profile_locations` should return `country` so the picker reloads it.
- Runner: call `saturation_followups` and use `market_country_code` where phone numbers are normalised (`discovery/normalize.py`).

## Picker states (polish)
The picker loads `territory_catalog` with a silent GET and shows a plain "could not load" message with a Try again button on
failure (no raw error text). With no place chosen it says so and names the next step (pick one and press Add); the same for
business types; a country with no listed cities offers "add the whole country". Selects carry aria-labels, category buttons
use `aria-pressed`, controls are at least 40px tall, wrap at 390px and show a focus ring. New Bangla strings are staged in
`translations/leadterr_bn.csv`. Tests: `tests/test_ui_leadterr.py`.
