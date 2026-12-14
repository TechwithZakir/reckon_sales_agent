# Google Places connectors: lookup by reference and hardened discovery

Updated 2026-12-14 (Sprint LC2). Code: `connectors/places_lookup.py`, `connectors/google_places.py`. Tests: `tests/test_places_*.py`.
Not legal advice: the open counsel review of Google's terms (see `chrome-extension.md`) still applies.

## 1. Lookup by reference (for "Save to Reckon")

Pure module, official Places API (New) only, the Company's own key. No page is read or fetched anywhere.

| Function | What it does | Tier |
|---|---|---|
| `parse_maps_reference(page_url, page_title)` | Name (title minus "- Google Maps", else the URL name segment), coordinates from the `@lat,lng` segment (fallback `!3d..!4d..`), region hint from the Google domain (`google.com.bd` gives BD; plain `google.com` none unless `gl=` is present). Reads the two strings only. A non-Google host yields the title only, no coordinates. | none |
| `search_reference(api_key, name, lat, lng, region, session=None, on_usage=None)` | Text Search, `locationBias` circle (500 m) round lat/lng, `maxResultCount` 3, mask `id, displayName, formattedAddress, location, primaryTypeDisplayName, googleMapsUri`. Returns `list[PlaceCandidate]`. | Pro |
| `place_details(api_key, place_id, session=None, on_usage=None)` | `GET places/{id}` with mask `id, websiteUri, nationalPhoneNumber, internationalPhoneNumber, rating, userRatingCount`. Call it only after the user picked a candidate. Returns `PlaceDetails`. | Enterprise |

* Errors are `ConnectorError` with `code`: `no_key`, `bad_request` (permanent), `auth` (401/403, permanent), `not_found` (404, permanent),
  `rate_limited` (429), `upstream_unavailable` (5xx), `timeout`, `network`, `bad_response`. Messages never contain the key, the response
  body or the URL query. Timeout 10 s per call. Place IDs are checked against `[A-Za-z0-9_-]{8,300}` so they cannot change the path.
* Usage hook: `on_usage(dict)` is called once per HTTP call, success or failure, with `operation` (`text_search`/`place_details`),
  `tier` (`pro`/`enterprise`), `ok`, `results`, `status`. A failing hook is ignored. LC1 counts from it.
* Storage: every result carries `retrieved_at` and `retain_until` (30 days). Only `place_id` may be kept longer. `FIELD_POLICY` is the
  same restricted policy as `GooglePlacesConnector.default_field_policy()` (`crm_sync` false).

## 2. Discovery connector hardening

`DiscoveryQuery.filters` keys (all optional):

* `purpose`: `ids` (free tier), `discovery` (Pro: no website/phone/rating), `full` (default, unchanged behaviour, Enterprise).
* `region_code`: two letters, default `BD`. Take it from the campaign.
* `bounds`: `{south, west, north, east}` or `{low:{lat,lng}, high:{lat,lng}}`; `bounds_mode`: `restrict` (default, `locationRestriction`) or
  `bias` (`locationBias`). Invalid rectangles are ignored. Use it to tile a city into rectangles.
* Page size is always 20. Google returns at most 60 results per query (3 pages): a larger `max_results` is cut to 60 and the last record
  gets a warning to split the area.

## 3. Cost estimate

`estimate_cost(queries, fields, used_this_month=0)` returns `CostEstimate(tier, calls, billable_calls, usd, pricing_date)`. Calls per
query = ceil(min(max_results, 60) / 20) (upper bound). List prices read from Google's pricing page on 2026-12-14 (`PRICING_DATE`):
Pro $32 per 1,000 with 5,000 free a month, Enterprise $35 per 1,000 with 1,000 free a month, IDs-only free. The highest field tier sets
the bill for the call. Re-read the page before trusting an estimate much later than that date.

## 4. Security notes

Fixed host `places.googleapis.com` (listed in `FIXED_HOST` of the SSRF inventory test). No URL comes from a customer or page. The key goes
only in the `X-Goog-Api-Key` header. The extension must send only the reference; LC1 resolves the Company on the server.
