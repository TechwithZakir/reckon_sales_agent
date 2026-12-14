# Chrome extension for Google Maps lead capture: feasibility (Phase B)

Status: feasibility and design only, 2026-12-14. No code. Not legal advice: items marked **[counsel]** need a lawyer's reading
of the primary terms before the owner decides.

## 0. Answer in one paragraph

**Automated scraping of Google Maps is not permitted** (by the Maps Platform terms for API content, and Google's consumer
terms for the web pages), and an extension that reads the Maps page and sends the data to our CRM does exactly that in a
different place, even when a human opens the page. We therefore design only compliant paths. In order: (1) the **official
Places API through our server connector** (it exists already: `connectors/google_places.py`), (2) a **"Save this business"
extension that does not read Google content from the page**: it sends only what the user is looking at as a *reference* (page
address and title, plus anything the user types or selects) and our server resolves it through the Places API with the Company's
own key, (3) **CSV/Sheet import**, (4) **OpenStreetMap**. A "read the visible place panel and post name, phone, website,
address" extension is technically easy and is **not recommended**; if the owner wants it anyway the risk is stated in section 3.

---

## 1. Legality and terms

### 1.1 What Google's documents say (with sources)

All sources read 2026-12-14. The Terms of Service and Service Specific Terms pages render in the browser and returned no text to
our fetcher, so the clauses below are as **quoted by Google's own Places policies page**, which cites them. **[counsel]** should
read the primary pages.

| Topic | What it says | Source |
|---|---|---|
| Scraping / bulk export (Maps Platform ToS section 3.2.3(a),(b)) | "Don't export, extract, or scrape Google Maps Content for use outside the Services. For example, don't pre-fetch, index, store, or redistribute Google Maps Content outside the Services; bulk download ... places information ...; or copy and save business names, addresses, or user reviews." | [Places API policies](https://developers.google.com/maps/documentation/places/web-service/policies) |
| Derived content (3.2.3(c)) | "Don't create content based on Google Maps Content." Example: using Places lat/lng for point-in-polygon analysis. | same |
| Caching exceptions | Place ID is exempt: "You can therefore store place ID values indefinitely." Latitude/longitude may be cached temporarily "for up to 30 consecutive calendar days" and then deleted. Other fields: store only as the Service Specific Terms expressly permit (that page could not be read). | same; also the [Service Specific Terms index](https://cloud.google.com/maps-platform/terms/maps-service-terms) (not readable by our fetcher) |
| Attribution | Show the Google Maps logo/text when displaying Places content (not needed when shown on a Google map). Credit authors of photos and reviews. | same |
| Lead generation / contact lists | **Not found** on the Places policies page. Could not be checked in the primary terms. | n/a |
| Pricing | Field mask is mandatory (omitted mask returns an error). Billed at the highest tier among requested fields. Text Search: IDs-only free; Pro $32 per 1,000 calls (5,000 free per month); Enterprise $35 per 1,000 (1,000 free per month); `websiteUri`, `nationalPhoneNumber`, `internationalPhoneNumber`, `rating`, `userRatingCount` are Enterprise; name, address, location, types are Pro; `id` is IDs-only. Page size 1-20, at most 60 results per query across pages. | [Pricing](https://developers.google.com/maps/billing-and-pricing/pricing), [Data fields](https://developers.google.com/maps/documentation/places/web-service/data-fields), [Text Search](https://developers.google.com/maps/documentation/places/web-service/text-search) |

Consumer terms for the web product (Google Terms of Service, and the Maps/Earth additional terms) forbid using automated means
to access or extract content and forbid copying Maps content for use outside Maps. We could not fetch their text in this phase,
so this is stated **from general knowledge, not verified** here. **[counsel]**

### 1.2 What the existing code already does, and the problem with it

`connectors/google_places.py` states "Scraping Google Maps web pages is deliberately not implemented", yet the same codebase
carries `maps_browser.py` (headless Chromium reading Google Maps) and four paid scraper vendors. Phase A recommends fencing
those. The extension must not become a fifth way to do the same thing.

Our own Places policy keeps name, address, website, phone, rating and review count for 30 days ("restricted", not copied to
the CRM until the company's website re-establishes them). That is a conservative position, but the 3.2.3(b) wording ("copy and
save business names, addresses") reads stricter than "30 days for every field". Whether 30-day storage of non-exempt fields is
acceptable under the Service Specific Terms is a **[counsel]** question; the safest storage is `place_id` indefinitely plus
fetching details on demand.

### 1.3 What an extension that reads the page the user is viewing means

* The user is allowed to *view* Maps. The terms restrict **extracting and storing** content for use outside the Services. A
  script that reads the DOM and posts name/phone/website/address to our database is extraction and storage, whether the person
  clicks once per place or a hundred times. Clicking a button does not change what the software does with the content.
* Doing it for many results ("capture visible results") is bulk extraction by any reading.
* Google's technical measures (page changes, rate limits, CAPTCHA, sign-in pressure) may flag extension-driven traffic; the
  consequence lands on **the user's Google account/IP**, and on us as the maker of the tool.
* Selectors break whenever Google changes the page; the extension would be a maintenance treadmill (the existing browser connector
  admits the same in its docstring).

### 1.4 Risk summary

| Risk | Likelihood | Impact | Comment |
|---|---|---|---|
| Google blocks or rate-limits the user's account or IP | Medium for list/bulk capture, low for single manual capture | Medium | Users blame the vendor |
| Terms breach claim against us or the Company (3.2.3, consumer terms) | Low-Medium; Google's enforcement is mainly technical, but the clause is explicit | High | Contract (not criminal) exposure, plus reputational |
| Chrome Web Store removes the extension | Medium if it is marketed as a Maps scraper; low if it is a general "save this business" tool | Medium | Store policy covers scraped data under Limited Use, see 2.7 |
| Data-protection claims (GDPR / UK GDPR / Bangladesh law) | Low for companies' public business contact data, higher where the data identifies a person (sole traders, owner names, personal mobile numbers) | Medium-High | Needs lawful basis, notice, erasure path |
| Token theft or CSRF against our endpoints | Low if designed as in 2.4 | High | Controls listed below |

### 1.5 Data-protection duties (GDPR, Bangladesh)

* Business contact data of a sole trader or a named person is personal data. For EU/UK targets: a lawful basis (legitimate
  interest for B2B, with a balancing note), a **notice at first contact** saying where the data came from, right to object and
  to erasure honoured (suppression list + deletion), data minimisation and retention limits, no special-category data, and
  restrictions on cold email/SMS under ePrivacy (PECR in the UK treats sole traders like consumers). The app already has
  suppression, approval gating and unsubscribe; it lacks a lawful-basis field and an erasure workflow (Phase A, rank 17).
* Bangladesh: a personal data protection law has been in development/issued recently; its current status and obligations must be confirmed by
  Bangladeshi counsel **[counsel]**. Until then treat it as GDPR-like: purpose limitation, minimisation, security, rights.
* In a user-driven capture the **Company (tenant) is the controller** and Reckon the processor; the extension's privacy policy
  and the Data Processing terms must say so.

### 1.6 Compliant alternatives, ranked

| Rank | Option | Terms position | Cost | Notes |
|---|---|---|---|---|
| 1 | **Official Places API through the server connector**, Company's own API key (or platform key if owner chooses) | Within terms when used as documented: field masks, attribution, only permitted storage (place_id indefinitely; coordinates 30 days; other fields per Service Specific Terms) | $0.032-0.035 per call (20 places) after free allowance | Already built; needs tiling, field-mask-by-purpose, cost preview (Phase A rank 5) |
| 2 | **Reference capture extension**: the extension sends the page address (contains the place's coordinates and name slug) and the page title; server runs a Places Text Search (name + `locationBias` around the coordinates, region from the Company) and the user confirms the match. Extension reads no Google content from the DOM. | Uses Google data only through the licensed API; the on-screen page is used as a pointer. **[counsel]** to confirm that sending the page address and title is not "extraction" | One Text Search call per capture | Best fit with the "user-driven, one-click" goal; works the same on any website (see 2.8) |
| 3 | **CSV / Google Sheet import** of the user's own lists | User's own data; Company is responsible for provenance | none | Phase A rank 7 |
| 4 | **OpenStreetMap / Overpass** | ODbL: attribution and share-alike for derived databases; no scraping prohibition | Hosting only | Good coverage varies by area; verify Bangladesh coverage per category |
| 5 | **Extension that reads the visible place panel** (name, phone, website, address) | Breaches 3.2.3(b) in spirit and likely in letter; consumer terms **[counsel]** | none | **Not recommended.** Describe only if the owner insists (section 3.3) |
| 6 | Automated list scraping, auto-scroll, auto-pagination, headless browsers, vendor scrapers | **Not permitted.** Do not build. | | |

---

## 2. Technical design of the compliant options

### 2.1 Architecture (Manifest V3)

```
Chrome extension "Reckon Lead Saver"                          Frappe site (the Company's Reckon Sales Agent)
┌──────────────────────────────────────────────┐            ┌───────────────────────────────────────────┐
│ popup / side panel (HTML+JS bundled)         │            │ api_v1_leadcapture.py (new)                │
│   - status, "Save this business", list/tag   │  HTTPS     │   POST capture  (idempotency key)          │
│   - duplicate warning, queue view            │ ─────────► │   GET  lookup   (duplicate check)          │
│ service worker (background)                  │  Bearer    │   GET  lists / tags / me                   │
│   - holds token in chrome.storage.session    │  token     │   POST resolve  (Maps reference → place)   │
│   - offline queue (chrome.storage.local)     │            │ token issue/revoke page (Desk, per user)   │
│ content script (optional, minimal)           │            │ resolves Company from the token's user     │
│   - runs only on user click (activeTab)      │            │ Sales Prospect (source "extension")        │
│   - page URL, title, selection, JSON-LD      │            └───────────────────────────────────────────┘
└──────────────────────────────────────────────┘
```

* **Manifest V3:** `manifest_version 3`, service worker (event-driven, no persistent background page), no `eval`, no remote
  code (all logic in the package; remote **data** such as lists and tags from our API is fine).
* **Permissions (minimal):** `activeTab` (access to the current tab only after the user clicks the toolbar button, so no
  broad host permission is needed to read the page address/title), `storage`, `sidePanel` (for the later list view), and one
  `host_permissions` entry for the site's own origin(s) for API calls. No `<all_urls>`, no `tabs` (activeTab gives the URL on
  click), no `cookies`, no `webRequest`. For self-hosted/white-label sites use `optional_host_permissions` and ask the user to
  grant their own site's origin at setup.
* **What the content script is allowed to read:** only on click, only page address, `document.title`, the user's text
  selection, and, on non-Google sites, `application/ld+json` and visible `mailto:`/`tel:` links. On Google Maps hosts the
  script is not injected at all; the service worker uses the tab's URL/title from `activeTab`.
* **No scraping loops:** one capture per click. No auto-scroll, no auto-pagination, no timers that visit pages, no background
  tab opening.

### 2.2 Authentication without storing passwords

Options considered:

| Option | Verdict |
|---|---|
| Session cookie from the Desk login | Works only if the extension holds `cookies`/host access and needs CSRF tokens; fragile and a broader permission. Rejected. |
| OAuth 2 (Frappe OAuth Client, Authorization Code + PKCE via `chrome.identity.launchWebAuthFlow`) | Cleanest and revocable; needs `identity` permission and an OAuth client per site. Good for SaaS with one hostname; awkward for tenants on their own hosts. **Phase 2 option.** |
| **Per-user extension token**, created on a Desk page "Connect the Chrome extension" | **Recommended for MVP.** User is already logged in on the web page; the page issues a random token (>= 32 bytes), shown **once**, stored hashed server-side (SHA-256 + pepper), with scopes (`capture:write`, `lookup:read`), label, created/last-used/IP-last, expiry (default 90 days), and a revoke button. The extension stores it in `chrome.storage.session` (cleared on browser close) or `local` if the user ticks "keep me signed in", never in page-accessible storage. |

The existing public API (`api_public.py`, `api_developer.py`) already issues per-user key/secret pairs with
`secrets.token_hex(24)` and `Authorization: token key:secret`, limited to the user's Company. The extension token should be a
**separate** credential type with narrower scopes (it must not be able to read people or send messages), but the issue/revoke UI
and tenant resolution can reuse that machinery.

### 2.3 Tenant resolution, CSRF, CORS, rate limits

* **Company is resolved on the server from the token's user** (`tenant.current_company`), never from the request body. A request
  naming another Company is ignored/rejected. Matches the standing rule in `CLAUDE.md`.
* **CSRF:** Bearer-token API calls carry no ambient cookies, so classic CSRF does not apply; the endpoints must **ignore
  session cookies** (require the token header; reject cookie-only requests) so a web page cannot trigger a capture through the
  user's logged-in browser. Frappe's own token auth is CSRF-exempt, cookie sessions are not; keep it that way.
* **CORS:** the service worker calls the API with host permission, which does not need CORS. Do **not** add
  `Access-Control-Allow-Origin: *`. If a CORS header is needed, allow only the extension origin (`chrome-extension://<id>`),
  read from site config.
* **Rate limits:** per token and per Company (for example 60 captures per hour, 500 per day, plus the Company's discovery
  quota counted as `Discovery Result` so the extension cannot bypass plan limits); 429 with `Retry-After`; lockout and token
  auto-revoke on abnormal patterns (hundreds per minute).
* **Idempotency:** client generates a UUID per capture and sends `Idempotency-Key`; server stores key+Company for 7 days and
  returns the original response on replay (offline queue retries are safe).
* **Input is untrusted:** length-limited, HTML-stripped, URLs validated (http/https only), phone/email normalised with the
  campaign's country; output always escaped in Desk views.

### 2.4 Deduplication and duplicate warning

Server key order, reusing `discovery/dedup.py`: (1) `place_id` stored as `external_id` with source `google_places_api`; (2) normalised
website domain; (3) normalised phone; (4) normalised name + city; (5) fuzzy flag. `GET lookup` returns "already in your CRM"
(prospect, status, owner, last activity, whether suppressed) so the popup can warn **before** saving: "Saved by Rahim on 3 Dec",
"On your do-not-contact list". A suppressed or do-not-contact business is saved only as a record with `do_not_contact` and the
popup says so.

### 2.5 Bulk "capture visible results" (later phase, constrained)

Not offered for Google Maps. For compliant pages (a company's own website, an association directory the user may use, search
results the user pastes), a side panel can list candidate links the user selects and captures **one at a time, user-paced**: a minimum
2 s between saves, a visible counter, a hard cap of 25 per batch, and a stop button. It never scrolls or paginates for the user.

### 2.6 Tags, campaign, list, offline queue

* Popup fields: list or campaign (dropdown from `GET lists`), tags (chips), note, owner (default self), consent/source note.
* Offline queue: on network failure or 5xx, captures are held in `chrome.storage.local` (max 50, max 24 h, oldest dropped with a
  visible warning), retried with the same idempotency keys, cleared on token revoke or sign-out. Queue holds only the reference
  and user-entered fields, never Google page content.

### 2.7 Frappe endpoints (new file `api_v1_leadcapture.py`)

| Endpoint | Method | Purpose |
|---|---|---|
| `leadcapture.me` | GET | Token check; returns Company name, user, scopes, limits left |
| `leadcapture.lookup` | GET | `place_id`, `domain`, `phone`, `name`+`city`, `source_url` → duplicates and suppression status |
| `leadcapture.resolve` | POST | `{page_url, page_title, lat, lng, region}` → server Places Text Search with the Company's key → up to 3 candidates (name, address, place_id, plus Enterprise fields only after the user selects one) |
| `leadcapture.capture` | POST | Idempotent save of a chosen place or a typed/selected business; returns prospect name, `created`/`duplicate` |
| `leadcapture.lists` | GET | Campaigns/lists/tags the user may add to |
| Desk page `lead_capture_tokens` | page | Issue (shown once), list, rename, revoke tokens; shows last use |

Permissions and consent fields on the created `Sales Prospect`: `source_type = "extension"`, `capture_method`
(`reference` / `manual`), `captured_by` (user), `captured_at`, `source_url` (the address the user was on, stripped of query
tracking), `review_status = "Pending"` (a human still approves before CRM; the existing review queue and field policy apply),
`consent_source` left empty (this is a cold B2B lead, not a consented contact), `lawful_basis` and `country` when Phase A rank 17
adds them. Requires role `Sales Agent User`, a valid token, and an active subscription (`assert_entitled`). Audit: every
capture goes to `log_activity` with actor type `user` and the token label.

### 2.8 Chrome Web Store requirements

From the [Chrome Web Store program policies](https://developer.chrome.com/docs/webstore/program-policies/policies) (read
2026-12-14) and [Improve extension security](https://developer.chrome.com/docs/extensions/develop/migrate/improve-security):

* **Single purpose:** "An extension must have a single purpose that is narrow and easy to understand." Ours: "Save the business
  on the page you are viewing to your Reckon Sales Agent." No bundled unrelated features.
* **Minimal permissions:** "Request access to the narrowest permissions necessary"; no "future proofing". Hence `activeTab`
  rather than host permissions on Google.
* **Privacy policy and disclosure:** required whenever user data is handled, linked in the dashboard, with a prominent
  in-product disclosure and consent **before** collection; dashboard declarations must match behaviour. A **Limited Use**
  statement on our site: "will adhere to the Chrome Web Store User Data Policy, including the Limited Use requirements".
  Limited Use also applies to "scraped content or otherwise automatically gathered user data", and no use for ads, no sale.
* **No remotely hosted code** in MV3: no `eval`, no `new Function`, no script from a server or CDN; "all of your extension's
  logic must be part of the extension package." Fetching **data** (JSON lists/tags) is allowed.
* **Security:** modern cryptography (HTTPS only), no obfuscation (minify is fine), 2-step verification on the developer account.
* **Not allowed/risky:** deceptive installation, messages sent on a user's behalf without confirmation (we send nothing),
  circumventing login restrictions.
* Not verified in this phase (the fetched pages did not cover them): the developer registration fee and typical review time,
  and the permission-gating details of `sidePanel` and `identity`. Check the [Chrome Web Store registration page](https://developer.chrome.com/docs/webstore/register)
  and the API references before planning dates.
* Distribution alternative for sensitive tenants: **unlisted** store listing or enterprise policy force-install, which avoids public
  marketing and keeps the review focused.

### 2.9 Security checklist

1. No scraping loops, auto-scroll or machine-speed pagination; one action per click; global per-token rate limit.
2. Store no Google content beyond what the licence allows: reference capture keeps `place_id` and what the API returns under
   the existing Places field policy (30-day restricted fields, not copied to CRM until website-confirmed).
3. XSS: the extension UI renders with `textContent` (never `innerHTML`), strict CSP (`script-src 'self'`), no inline scripts, no
   third-party libraries loaded at runtime; server escapes all stored values on display.
4. Token theft: token in `chrome.storage.session` by default; never in a content script or page context; never logged; shown once;
   hashed at rest; per-token last-used and IP; instant revoke; auto-expire; revoke-all on password change/user disable.
5. Message passing: validate `sender.id` and origin for `runtime.onMessage`; no `externally_connectable`.
6. Server: ignore cookies for these endpoints, verify scope per call, resolve Company from the token, rate limit, idempotency,
   size-limit bodies, reject URLs to private addresses if the server later fetches them (reuse `research/url_safety.py`).
7. Supply chain: lockfile, no runtime-fetched dependencies, signed releases, minimal build tooling.
8. Privacy: no analytics in the extension; no browsing history read; capture only on click.

---

## 3. Recommendation, risk statement and phases

### 3.1 Recommendation

Do **not** build a Google Maps scraper in any form. Build "**Save to Reckon**": a small MV3 extension that captures a business
the user is looking at **by reference** (and from any website's structured data), backed by the **server-side Places API
connector** that already exists. Pair it with Places hardening (tiling, field masks by purpose), CSV/Sheet import and OSM.

### 3.2 Explicit risk statement

Even the reference design relies on a reading of Google's terms that has not been tested with counsel: that sending the page
address and title as a lookup key is not "extraction" and that the Places API result is then used as licensed. Residual
risks: (a) Google could view extension-assisted capture on Maps as automated use; (b) 30-day storage of non-exempt Places fields
may exceed what the Service Specific Terms permit; (c) the Chrome Web Store may reject an extension whose listing mentions Google
Maps scraping; do not market it that way; (d) personal data handling for sole traders. The owner accepts these risks, or
chooses Option 1 only (server connector, no extension).

### 3.3 If the owner insists on reading the visible place panel anyway

State plainly: this is the non-compliant path (rank 5). Mitigations would be limited to: one place per click, no auto-pagination,
only fields visible on screen, store name only plus the Maps address as a link, ship as an unlisted/enterprise build, and a
written risk acceptance from the owner. We recommend against it, and the design in section 2 deliberately does not include a
panel reader.

### 3.4 Phased plan, sizes and file ownership

| Phase | Scope | Size | Files (new unless noted) | Owner lane |
|---|---|---|---|---|
| 0 | Counsel review of terms and privacy, owner decisions (section 4) | S | none | Owner |
| 1 (MVP) | Token issue/revoke Desk page; `api_v1_leadcapture.py` (`me`, `lookup`, `resolve`, `capture`, `lists`); `leadcapture/` package (token store, rate limit, idempotency, resolve via Places connector, tests); extension popup: save current page by reference, duplicate warning, tags/list, offline queue; privacy policy page; Places connector gains `locationBias` and field-mask-by-purpose | M-L (about 3-4 weeks) | `reckon_sales_agent/api_v1_leadcapture.py`, `reckon_sales_agent/leadcapture/*`, `reckon_sales_agent/reckon_sales_agent/page/lead_capture_tokens/*`, DocType `Sales Extension Token` and `Sales Capture Receipt` (JSON, **lead-owned shared DocType**), `extension/` (separate folder, not in the Python package), `docs/lead-agent/*`, `tests/test_leadcapture_*.py`; small edit to `connectors/google_places.py` | frappe-engineer (backend), ui-engineer (page, popup), qa-security-engineer (tenant, token, CSRF, rate-limit tests); lead edits `hooks.py`, `patches.txt`, shared DocType JSON, CHECKLIST |
| 2 | Side panel with a list of saved items, user-paced multi-capture from permitted pages, JSON-LD capture on any website, OAuth + PKCE option, per-Company admin view of extension use | M | extension `sidepanel/`, `api_v1_leadcapture.py` additions | same |
| 3 | OSM source, bulk import v2, review-queue v2 integration (filters by source = extension), analytics by capture method | M each | per Phase A | per Phase A |
| 4 | Store submission (unlisted first), monitoring, key rotation runbook | S | `extension/store/*`, `docs/runbooks/*` | devops-engineer |

Do not touch while other sessions run: `conversations/*`, `content_studio/*`, `api_v1_conversations*`, `api_v1_content*`,
`page/content_*`. The extension work above stays in new files plus lead-owned shared files.

---

## 4. Decisions the owner must make

1. **Go / no-go and scope:** (a) server Places connector only, (b) plus reference-capture extension (recommended), (c) plus a
   page-panel reader (not recommended, requires written risk acceptance).
2. **Who is the Google customer:** Reckon's platform key or each Company's own Places API key (own key keeps terms and billing
   with the Company; recommended for the extension).
3. **Counsel review** of the Maps Platform ToS 3.2.3, Service Specific Terms (Places storage), consumer Maps terms, and of the
   30-day retention of non-exempt fields; decision whether to move to place_id-only storage.
4. **Data-protection stance:** controller/processor wording, countries in scope, sole-trader handling, Bangladesh law status.
5. **Distribution:** public store listing, unlisted listing or enterprise force-install; who owns the Chrome developer account
   (fee and review time to be confirmed on Google's page).
6. **Token policy:** default expiry (90 days proposed), scopes, whether a manager may revoke other users' tokens (proposed: yes).
7. **Limits:** captures per hour/day per user and whether captures count against the monthly `Discovery Result` quota (proposed: yes).
8. **Fate of the existing Google-scraping connectors** (Phase A decision 1), since shipping a compliant extension next to them undermines the position.

## 5. Sources

* [Places API policies](https://developers.google.com/maps/documentation/places/web-service/policies) (scraping, caching, attribution; read 2026-12-14)
* [Google Maps Platform pricing](https://developers.google.com/maps/billing-and-pricing/pricing) and [Places SKU details](https://developers.google.com/maps/billing-and-pricing/sku-details/places)
* [Place data fields (New)](https://developers.google.com/maps/documentation/places/web-service/data-fields) and [Text Search (New)](https://developers.google.com/maps/documentation/places/web-service/text-search)
* [Maps Platform Service Specific Terms](https://cloud.google.com/maps-platform/terms/maps-service-terms) and [Terms of Service](https://cloud.google.com/maps-platform/terms): listed, **not readable by our fetcher**
* [Chrome Web Store program policies](https://developer.chrome.com/docs/webstore/program-policies/policies)
* [Chrome extensions: improve security (no remotely hosted code)](https://developer.chrome.com/docs/extensions/develop/migrate/improve-security)
* Internal: `connectors/google_places.py`, `connectors/maps_browser.py`, `discovery/dedup.py`, `api_public.py`, `api_developer.py`, `tenant.py`

## 6. Decision record (2026-12-14, after owner approval)

The owner approved Phase 1: the compliant "Save to Reckon" extension (reference capture, no reading of the Google Maps page)
and the server-side Places connector. Built in sprints LC1 (backend, `api_v1_leadcapture.py`, `leadcapture/`), LC2
(`connectors/places_lookup.py`, discovery hardening) and LC3 (`extension/`). LC4 (Desk token page, privacy page) is still to do.

Defaults used (the recommended ones from section 4; the owner can change them):

* Google customer: **the Company's own Places API key** (`leadcapture_places_key` on Sales Agent Settings).
* Tokens expire after **90 days**; scopes `capture:write` and `lookup:read`; revocable at any time.
* Distribution: **unlisted** store listing (or enterprise force-install).
* Every capture **counts against the Discovery Result quota**.
* The whole feature is behind a Company setting (`leadcapture_enabled`) that is **off by default** until the owner turns it on.

**Still open (not decided):** counsel review of Google's Maps Platform terms (3.2.3, Service Specific Terms, consumer Maps
terms) and of the 30-day retention of non-exempt Places fields; the data-protection stance (countries, sole traders, Bangladesh
law); who owns the Chrome developer account; per-user limits. **Not built and not to be built:** a reader of the Google Maps
place panel, auto-scroll or auto-pagination, any scraping.
