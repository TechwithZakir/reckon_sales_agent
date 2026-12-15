# Save to Reckon: operations, defaults and open decisions (sprint LC1)

Status: backend built 2026-12-14. Contract: `leadcapture-api.md`. Design and legal background: `chrome-extension.md`.

## What exists

| Piece | Where |
|---|---|
| API (extension and Desk functions) | `reckon_sales_agent/api_v1_leadcapture.py` |
| Logic: tokens, scopes, limits, idempotency, input cleaning (pure) | `reckon_sales_agent/leadcapture/{tokens,scopes,limits,idempotency,inputs,errors}.py` |
| Database access and the service | `leadcapture/store.py`, `leadcapture/service.py`; Places adapter `leadcapture/places.py` |
| DocTypes | `Sales Extension Token`, `Sales Capture Receipt` (both Company-owned, in `COMPANY_DOCTYPES`) |
| Settings | Sales Agent Settings: `leadcapture_enabled` (off by default), `leadcapture_places_key` (Password, the Company's own key) |
| Prospect fields | `capture_method` (reference / manual), `captured_by`, `captured_at` on Sales Prospect |
| Housekeeping | `leadcapture.service.purge`, daily: receipts older than 7 days removed, tokens past their end date marked Expired |
| Tests | `tests/test_leadcapture_{pure,service,api,doctypes}.py` with `tests/lc_support.py`; a real-database check in `ci_smoke.py` |

## Owner defaults (recorded 2026-12-14)

1. **The Company's own Places API key** (billing and terms with the Company), stored as a Password field in its Sales Agent Settings.
2. **Tokens expire after 90 days**; at most 10 active per person; a manager or admin may switch off anyone's in the Company.
3. **Unlisted Chrome Web Store distribution** (decided for LC3 and the store submission).
4. **Every capture counts against the Discovery Result quota.** Implemented as: each *new* prospect uses one; a duplicate, an
   idempotent replay, `lookup`, `resolve` and `lists` use none (nothing new was kept). `resolve` and the details call bill the
   Company's own Google account instead.
5. **The whole feature sits behind the Company setting `leadcapture_enabled`, off by default** until the owner turns it on. While
   it is off every extension call answers `403 feature_off` and no token can be issued; existing tokens stay but do nothing.
6. Counsel review of Google's terms and the other section 4 decisions of `chrome-extension.md` stay **open**. Not built, ever: a
   reader of the Google Maps page, scraping, auto-pagination.

## Security notes

* Token: `rsl_<16 hex>.<43 url-safe>`; only HMAC-SHA-256(pepper, secret) is stored. The pepper is `leadcapture_token_pepper` in
  site config; if it is missing it is derived from the site `encryption_key`; with neither, token issue and sign-in fail closed.
  Rotating the pepper signs every extension out (acceptable and documented).
* Extension functions are guest-allowed and authenticate only by the `X-Reckon-Token` header (never `Authorization`, see below). They never read the session user;
  each call runs as the token's user (`acting_as`) and the previous session user is restored afterwards, so a logged-in browser
  of another Company cannot influence the Company, the permissions or the audit actor.
* One uniform 401 for missing, malformed, unknown, wrong, expired, revoked and no-longer-allowed tokens. Failed sign-ins are
  limited to 30 per address per 10 minutes.
* A token ends when its user is disabled, loses all Sales Agent roles, or no longer has an active assignment to the token's Company.
* Inputs are length limited, HTML and control characters removed, URLs must be http(s) with a public host (no user name, no
  localhost or private address). Tracking parameters and the fragment are stripped from `source_url`.
* Nothing from a Google page is read; the Places API result for a chosen place keeps website and phone for 30 days under the
  existing Places field rules (`retention_until`, `provenance_json`); `place_id` is kept as the source reference.
* Tags are written without firing automations; the prospect is `Pending` so a person still reviews it.
* No secret in logs or answers: the token, its hash and the Places key never appear in a response or in `frappe.log_error`.

## Site configuration

| Key | Meaning |
|---|---|
| `leadcapture_token_pepper` | Optional secret for hashing token secrets (else derived from `encryption_key`) |
| `leadcapture_limits` | Optional overrides of the shipped limits, e.g. `{"token": {"capture": [30, 200]}, "company": {"request": [2000, 10000]}}` (`[per hour, per day]`) |

## Checks to make on a real bench (the unit tests use an in-memory stand-in for Frappe)

* `ci_smoke._leadcapture_check` exercises token issue, sign-in, capture, replay, duplicate and revoke on MariaDB (CI migrate job).
* Frappe's own handling of an `Authorization: Bearer ...` header it does not recognise: **v16 rejects it with 401 `AuthenticationError`**
  (`frappe.auth.validate_auth`, confirmed on the sandbox bench). That is why the token travels in `X-Reckon-Token`.
* CORS: not needed (the extension uses host permission with `credentials: "omit"`); do not add `Access-Control-Allow-Origin`.

## Not done here (other lanes)

* The Places connector (`connectors/places_lookup.py`, LC2), the extension (`extension/`, LC3), the Desk token page and the
  privacy page (LC4).
* Phase 2 of `chrome-extension.md` (side panel, OAuth + PKCE, per-Company admin view of extension use).
