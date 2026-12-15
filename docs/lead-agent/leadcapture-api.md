# "Save to Reckon" capture API: the contract (sprint LC1)

Status: contract v1, 2026-12-14. LC3 (the extension) builds against exactly this; LC4 (Desk token page, privacy page) uses the
Desk functions in section 9. Anything not written here is not promised. Design background: `chrome-extension.md` sections 1 to 3.
Operations, limits and owner decisions: `leadcapture.md`.

## 1. Rules that hold for every call

* URL: `https://<site>/api/method/reckon_sales_agent.api_v1_leadcapture.<function>`.
* **Extension functions** (`me`, `lookup`, `resolve`, `capture`, `lists`) are guest-allowed endpoints that authenticate
  themselves with a header:

  ```
  X-Reckon-Token: rsl_<token_id>.<secret>
  ```

  Not `Authorization`: Frappe v16 answers 401 `AuthenticationError` to any two-part `Authorization` header it does not
  recognise (Bearer or token) before our code runs. Found on erpdev 2026-12-15; fixed in 6c170a3 (extension 0.1.1).

  They **ignore session cookies completely**: a logged-in browser, another user's cookie or a missing cookie changes nothing.
  The extension must call with `credentials: "omit"`. Never send cookies, never send a CSRF token.
* **The Company is never in the request.** It is the Company of the person the token was issued to, read on the server. A
  `company` field in a body or query string is ignored.
* Methods: `me`, `lookup`, `lists` are `GET`; `resolve`, `capture` are `POST`. A wrong method is refused.
* POST body: JSON, `Content-Type: application/json` (or `text/plain`). Maximum 32 KB. Unknown fields are ignored.
* Every answer is JSON:

  ```json
  {"ok": true, "data": { ... }}
  {"ok": false, "error": "A plain sentence a business user can read.", "code": "machine_code", "retry_after": 120}
  ```

  `retry_after` (seconds) appears only on 429. The answer also carries `Cache-Control: no-store` and, on 429, `Retry-After`.
* Everything is behind the Company setting **Sales Agent Settings > `leadcapture_enabled`** (off by default). While it is off every
  extension function answers `403 feature_off`.
* No secret ever comes back after the token is issued: not the token, not its hash, not the Company's Places key.

### Error codes

| HTTP | `code` | When | What the extension should do |
|---|---|---|---|
| 400 | `bad_request` | Missing or invalid field, text too long, bad URL, bad key format | Show the sentence; fix the input |
| 401 | `invalid_token` | Header missing or malformed, token unknown, wrong secret, **expired, revoked**, or its user no longer allowed. One uniform answer for all of these. | Clear the stored token; ask the user to connect again |
| 403 | `forbidden_scope` | Token lacks the scope this function needs | Tell the user to create a new connection |
| 403 | `feature_off` | The Company has not switched the feature on | Show "ask your admin to turn on Save to Reckon" |
| 403 | `quota_exceeded` | Monthly Discovery Result quota is used up | Show the sentence; stop retrying |
| 403 | `not_entitled` | No active Sales Agent subscription for the Company | Show the sentence |
| 404 | `not_found` | Unknown function | n/a |
| 405 | `bad_method` | Wrong HTTP method | n/a |
| 409 | `no_places_key` | `resolve` needs the Company's own Places key and none is set | Offer "save by typing it in" (`capture` without `place_id`) |
| 409 | `idempotency_conflict` | Same `Idempotency-Key`, different body | Generate a new key |
| 413 | `too_large` | Body over 32 KB | n/a |
| 429 | `rate_limited` | A per-token or per-Company limit (section 6) | Wait `retry_after` seconds; keep queued captures |
| 429 | `token_revoked_burst` | The token was auto-revoked for an abnormal burst (it is already dead) | Treat as `invalid_token` |
| 502 | `places_unavailable` | Google Places failed or timed out | Retry later; `capture` still works without `place_id` |
| 500 | `server_error` | Anything unexpected; nothing is leaked | Retry later |

## 2. Token

* Format: `rsl_<token_id>.<secret>`; `token_id` is 16 hex characters, `secret` is 43 URL-safe characters (256 bits).
* Shown **once**, when issued (section 7). The server keeps only an HMAC-SHA-256 of the secret under a site-config pepper
  (`leadcapture_token_pepper`, else derived from the site `encryption_key`), compared in constant time.
* Scopes: `capture:write` (function `capture`) and `lookup:read` (functions `lookup`, `resolve`, `lists`). `me` needs either.
  Tokens issued today carry both.
* Lifetime 90 days (`expires_on`); revocable at any time; ends at once when its user is disabled, loses the Sales Agent role or
  leaves the Company.

## 3. `me` (GET)

No parameters. Use it to check a stored token and to show "connected to <Company>".

```json
{"ok": true, "data": {
  "api_version": 1,
  "company": "Acme Ltd", "user": "rahim@acme.com", "full_name": "Rahim Uddin",
  "label": "Rahim's laptop", "scopes": ["capture:write", "lookup:read"],
  "expires_on": "2027-03-14 10:02:11", "days_left": 89,
  "places_lookup": true,
  "limits": {"capture_per_hour": 60, "capture_per_day": 500, "resolve_per_hour": 120, "resolve_per_day": 600},
  "remaining": {"capture_hour": 58, "capture_day": 480, "resolve_hour": 119, "resolve_day": 590},
  "quota": {"used": 112, "limit": 1000}
}}
```

`places_lookup` is `true` when the Company has saved its own Places key (so `resolve` can work).

## 4. `lookup` (GET): is it already saved?

Query parameters, all optional but at least one required: `place_id`, `domain` (or a full website address), `phone`,
`name` together with `city`, `source_url`. Maximum length 300 each. Local database only: it never calls Google and is free.

```json
{"ok": true, "data": {
  "already_saved": true,
  "suppressed": false,
  "matches": [{
    "prospect": "PROS-00231", "business_name": "Dhaka Fresh Foods", "city": "Dhaka",
    "matched_on": ["place_id", "domain"],
    "status": "Pending", "do_not_contact": false,
    "saved_by": {"user": "rahim@acme.com", "name": "Rahim Uddin"}, "saved_on": "2026-12-03 09:41:00",
    "via": "extension"
  }]
}}
```

* `matched_on` values: `place_id`, `source_url`, `domain`, `phone`, `name_city`. At most 10 matches.
* `suppressed` is `true` when the phone or domain you sent is on the Company's do-not-contact list; `do_not_contact` on a match
  says that record is flagged. Show "On your do-not-contact list".
* `saved_by` is empty (`null`) for records that were not captured by a person.

## 5. `resolve` (POST): which place is this page?

Body (all optional except that a business name must be known: from `page_title`, from `page_url`, or from `name`):

```json
{"page_url": "https://www.google.com/maps/place/Dhaka+Fresh/@23.78,90.41,17z/...", "page_title": "Dhaka Fresh - Google Maps",
 "lat": 23.78, "lng": 90.41, "region": "BD", "name": ""}
```

The server reads **only these strings** (it never fetches the page), then asks the official Places API (New) with the
**Company's own key** for up to 3 candidates (IDs and Pro-tier fields only; no website, no phone yet). Explicit `lat`, `lng`,
`region`, `name` win over what is parsed from the address.

```json
{"ok": true, "data": {
  "reference": {"name": "Dhaka Fresh", "lat": 23.78, "lng": 90.41, "region": "BD"},
  "candidates": [{
    "place_id": "ChIJxxxxxxxxxxxx", "name": "Dhaka Fresh Foods", "address": "House 4, Road 2, Dhanmondi, Dhaka",
    "category": "Grocery store", "lat": 23.7801, "lng": 90.4102,
    "saved": null
  }]
}}
```

`saved` is the same object as one `matches` entry of `lookup` when that place is already in the CRM, so the popup can warn
before saving. An empty `candidates` list is a normal answer. `resolve` counts against the `resolve` limits and bills the Company's
own Google account, not the Discovery quota.

## 6. `capture` (POST): save one business

Header **`Idempotency-Key: <key>`** is required: 8 to 80 characters from `A-Za-z0-9_-` (a UUID is fine), generated by the
extension once per capture and **reused on every retry** (offline queue, timeouts).

```json
{"business_name": "Dhaka Fresh Foods",
 "place_id": "ChIJxxxxxxxxxxxx",
 "website": "https://dhakafresh.example", "phone": "+8801711000000", "email": "", "address": "House 4, Road 2, Dhanmondi",
 "city": "Dhaka", "country": "BD", "category": "Grocery",
 "page_url": "https://www.google.com/maps/place/...", "note": "Met the owner", "tags": ["dhanmondi", "grocer"],
 "discovery_campaign": ""}
```

* `business_name` required (max 140). Every other field optional, trimmed, control characters and HTML removed, and length
  limited (`website`/`page_url` 1000, `note` 1000, `tags` at most 10 of 40, others 140). `website`, `page_url` must be
  `http` or `https` with a public host; anything else is a `400`.
* `capture_method` is **`reference`** when `place_id` is sent (the server then also fetches the website and phone from the
  Places API with the Company's key, kept for 30 days under the existing Places field rules, and keeps `place_id` as the source
  reference) and **`manual`** otherwise. If that fetch fails the business is still saved from what was sent.
* The server creates a Sales Prospect: `source_type = "extension"`, `review_status = "Pending"` (a person still approves it),
  `captured_by` = the token's user, `captured_at` = now, `source_url` = `page_url` with tracking parameters and fragment removed.
* **Quota:** a new record counts one **Discovery Result**. Duplicates, replays, `lookup`, `resolve` and `lists` do not.
* **Duplicates:** matched by `place_id`, then website domain, phone, name plus city. A duplicate creates nothing and does not
  count; the answer says which record it is.
* **Do-not-contact:** if the phone, website or email is on the Company's suppression list, the business **is saved flagged**
  (`do_not_contact = 1`) and the answer says so; it can never be contacted from it.

```json
{"ok": true, "data": {
  "result": "created",
  "prospect": "PROS-00232", "business_name": "Dhaka Fresh Foods", "review_status": "Pending", "capture_method": "reference",
  "flagged": false, "flags": [],
  "duplicate_of": null,
  "message": "Saved. It waits in your review list.",
  "replayed": false,
  "quota": {"used": 113, "limit": 1000}
}}
```

* `result`: `created` or `duplicate`. For `duplicate`, `duplicate_of` is a `lookup` match object and `prospect` is that record.
* `flags`: any of `do_not_contact`. `flagged` is `true` when `flags` is not empty.
* **Replay:** the same `Idempotency-Key` from the same user within 7 days returns the **original answer** with `"replayed": true`
  and does nothing again (no second record, no second quota use). Same key with a different body: `409 idempotency_conflict`.
  Failed attempts (4xx, 5xx) are not remembered, so a retry after a failure runs normally.

## 7. `lists` (GET)

```json
{"ok": true, "data": {"tags": ["dhanmondi", "grocer"], "campaigns": [{"id": "DISC-0004", "title": "Dhaka grocers"}]}}
```

`tags`: the Company's most used prospect tags (up to 50). `campaigns`: open discovery campaigns the user may file into (up to 50).
The extension may send one of these ids as `discovery_campaign` in `capture`; an id from another Company is refused as `400`.

## 8. Limits (per hour and per day, per token and per Company)

429 with `Retry-After`. Counters are fixed windows (the clock hour and the calendar day, UTC).

| Counter | Per token, hour / day | Per Company, hour / day |
|---|---|---|
| any extension call | 600 / 3,000 | 3,000 / 15,000 |
| `resolve` | 120 / 600 | 600 / 3,000 |
| `capture` attempts | 60 / 500 | 300 / 2,000 |

**Abnormal burst:** more than 120 calls, or more than 20 capture attempts, from one token within one minute revokes that token
at once (answer `429 token_revoked_burst`; later calls `401 invalid_token`) and writes an activity line for the managers.
Values can be tuned in site config (`leadcapture_limits`); the figures above are the shipped defaults.

## 9. Desk functions (normal Frappe session, CSRF as usual): for the token page (LC4)

Called from the Desk page with `frappe.call`. They need a logged-in user with a Sales Agent role and an active subscription;
the Company is the user's own (never sent). `issue_token` additionally needs `leadcapture_enabled`.

| Function | Method | Arguments | Result |
|---|---|---|---|
| `status` | GET | none | `{"enabled": false, "places_key_set": false, "can_manage": true, "token_days": 90, "scopes": [...], "extension_api": "/api/method/reckon_sales_agent.api_v1_leadcapture."}` |
| `issue_token` | POST | `label` (1 to 60 chars) | `{"token": "rsl_...", "token_id": "...", "label": "...", "expires_on": "...", "scopes": [...], "shown_once": true}` |
| `list_tokens` | GET | `all_users` (0/1, managers only) | `{"tokens": [{"token_id", "label", "user", "full_name", "status": "Active/Revoked/Expired", "created_on", "expires_on", "last_used_on", "last_used_ip", "use_count", "scopes", "revoked_on", "revoked_by", "revoke_reason"}]}` |
| `revoke_token` | POST | `token_id` | `{"revoked": true}` |
| `revoke_all` | POST | `user` (optional; managers only, defaults to the caller) | `{"revoked": 3}` |

* A normal user sees and revokes **their own** tokens. A Sales Agent manager or admin sees and revokes **everyone's in their
  Company**. A token of another Company looks like it does not exist (`404`-style "not found" sentence).
* `issue_token` returns the full `rsl_...` string exactly once. It is never stored, logged or listed again. A user may hold at
  most 10 active tokens.
* `last_used_ip` is the last caller's address, shown to the owner of the token and managers only.

## 10. What is stored

* `Sales Extension Token`: Company, user, label, scopes, token id, secret hash, status, dates, last use, use count.
* `Sales Capture Receipt`: one per accepted `capture` (Company, user, key hash, request hash, the response, expiry after 7 days).
  Receipts hold no secret; the key is stored hashed.
* `Sales Prospect` gains `capture_method`, `captured_by`, `captured_at`.
* Nothing from a Google page is read or stored by the server except what the Places API returns for a place the user picked.
