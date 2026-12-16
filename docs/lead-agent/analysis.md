# Lead Agent: analysis of lead capture and crawling (Phase A)

Status: analysis only, 2026-12-14, against `main` at 31cf4d2. No code was changed and nothing was committed.
Scope: how leads get into Reckon Sales Agent today, what is real, what is weak, and what to build next.
Companion: [chrome-extension.md](chrome-extension.md) (Phase B feasibility).

Convention in this file: **Real** = implemented and used by the normal flow. **Gated** = real code that stays off until the
platform vendor (and for some, the tenant) switches it on and accepts responsibility. **Experimental** = works against a page
we do not control and can break or breach terms. **Stub** = declared but not built. "Code" references are file paths in
`reckon_sales_agent/`.

---

## 1. How a lead travels today (end to end)

```
Business profile / Targeting profile ──► Discovery Campaign (planned searches, schedule)
        │                                     │  hourly jobs.run_scheduled_discovery  ─► build_plan
        ▼                                     ▼
 AI market brief (optional)          Sales Discovery Job (RQ worker, discovery/runner.py)
                                              │ per planned query: connector.discover()  ──► SourceRecord
                                              ▼
              apply_field_policy (per-field persist / retention / crm_sync / attribution)
                                              ▼
   find_duplicate (4 exact stages) ─► create Sales Prospect (Pending) or fill gaps of the existing one
                                              ▼   (suppression check, identity confidence, fuzzy duplicate flag)
        research/runner.py: verify website via web search, robots.txt, fetch up to N pages, parse emails/phones/socials,
        rule facts + optional AI facts (every AI fact must quote text found on a fetched page)
                                              ▼
        qualification/service.py + scoring.py (score-v1, deterministic) + probability.py (calibrated logistic)
                                              ▼
        Prospect Review page (approve / defer / reject / merge / research again)
                                              ▼   approve only
        crm_sync.sync_to_crm: CRM Organization + CRM Lead (Company scoped), only fields the source policy allows
                                              ▼
        Campaigns / automations: all outreach goes through approval, suppression, consent and limits
```

Inbound paths skip discovery: Signup forms (`/f/<key>`, `www/f.py`), landing pages (`www/l.py`), Meta lead ads (webhook and
CRM Lead Syncing) and LinkedIn Lead Gen (`leads_bridge.sync_linkedin_leads`, hourly) create an **approved** prospect through
`leads_bridge.inbound_lead`, with a call task, research and an AI first-reply draft (draft still needs approval).

---

## 2. Findings by area

### 2.1 Sources and connectors

| Connector (`connectors/`) | Kind | State | Notes |
|---|---|---|---|
| `google_places.py` (`google_places_api`) | Official Places API (New) Text Search | **Real, gated** (platform key, `places_terms_reviewed`) | Field mask asks for websiteUri, phone, rating, userRatingCount: all **Enterprise** tier, so every call is billed at the Enterprise rate. `regionCode` is hard-coded to `BD`. No location bias or radius, no cell tiling. Text Search returns at most 60 results per query, 20 per page. |
| `serpapi_maps`, `scrapingdog_maps`, `scrapingbee_maps`, `apify_maps` | Paid third-party services that scrape Google Maps | **Real, gated** (platform key, enabled flag, `maps_terms_ack`) | Same Google content as the Places API but obtained by a vendor that scrapes. The legal risk of Google's terms stays with whoever uses the data; the code treats them as one origin (`SAME_ORIGIN`) and applies the Maps field policy. |
| `maps_browser.py` (`google_maps_browser_experimental`) | Playwright headless Chromium on google.com/maps | **Experimental, gated** | The file itself states it is "not supported by Google, and restricted by Google's Terms of Service". Stops on CAPTCHA, declines the cookie wall, delays 3 s, caps at 100 places. It is automated reading of Google Maps pages, which Google's terms do not allow (see the Phase B document). Needs `playwright` on the bench, which CI does not exercise. |
| `brave_search.py` (web, place, LLM context) | Brave Search API | **Real, gated** | Good independent second source; Smart Sources uses it to corroborate. |
| `search_api.py`, `search_browser.py` | Google web search via SerpAPI/Scrapingdog/ScrapingBee, or a browser | **Real / Experimental** | The browser variant has the same terms problem as the Maps browser. |
| `multi_source.py` (Smart Sources) | Fan-out over every active places and page-context provider; merges the same business | **Real** | Raises identity confidence when independent origins agree. |
| `directory_crawler.py` (`permitted_directory`) | Crawls listing pages the tenant says it may use | **Real, gated** (`policy_reviewed`) | Best-built crawler in the app: SSRF-safe fetch, robots.txt per host, delay >= 1 s, page budget, path prefix, JSON-LD first, link fallback, optional AI extraction of listing pages. |
| `csv_import.py` (`manual_import`) + Capture Studio import | CSV | **Real** | Two paths exist (a discovery connector reading an attached CSV, and Capture Studio's People import with consent statement). They are not the same code and do not share a column mapper. |
| `fixture.py` | Demo data | **Real (test)** | Fine. |
| Forms, landing pages, Meta lead ads, LinkedIn Lead Gen | Inbound | **Real** | See 2.8 and 2.9. |
| OpenStreetMap / Overpass / Nominatim | | **Absent** (grep finds nothing) | |
| Company registries (RJSC Bangladesh, OpenCorporates) | | **Absent** | |
| Other directories (Yellow Pages style, Bing Places, Foursquare, HERE, TomTom) | | **Absent** | `permitted_directory` is the generic hook but each site needs a tenant to judge its terms. |
| Sheets import, extension capture | | **Absent** | |

Provider spend is capped per provider family per month through `providers/router.py` and `routing.py` (a counting HTTP session
that refuses requests past the vendor's cap). That is a sound design.

### 2.2 Discovery jobs and scheduling

* Campaign plan = (keyword x location) pairs, bounded by `target_count`, `per_query_limit` and platform `max_results_per_job`
  (`discovery/planner.py`, `targeting.py`). The plan is previewed before running and `plan_cursor` makes the next run search the
  next pairs, so scheduled runs walk the territory instead of repeating the first pairs. Good.
* Hourly `jobs.run_scheduled_discovery` re-plans and starts campaigns whose `schedule` (Daily, Weekly, Monthly) and run time are
  due; `recover_stuck_jobs` handles dead workers; per-query checkpoint commit so a retry resumes; savepoint per record so one
  bad record cannot fail the search; cancel flag is honoured between queries.
* Retries: 3 attempts with 2/4 s sleeps inside the worker, permanent errors stop the whole job. A single permanent error on one
  query (for example one bad keyword rejected with HTTP 400) ends the entire job.
* Jobs run one planned query at a time in one RQ job. There is no per-source concurrency control, no per-Company fairness
  between big and small jobs, and `time.sleep` blocks a worker.
* No "cost preview" before a run: the UI shows the lead limit used, but not the estimated provider spend of a plan.
* No geographic tiling: "Dhaka" + "pharmacy distributor" returns at most 60 results for the whole city. Coverage of dense
  cities needs many sub-area queries; the targeting profile supports `area` + `city` labels, but nothing splits a city
  automatically.

### 2.3 Enrichment

Done in `research/runner.py` + `parser.py` + `evidence.py` + `identity.py`:

* Website discovery for leads without one (`_verify`, web search through the router), "identity confidence" (0-100) from
  independent source origins, website reached, phone found on the site.
* Page crawl: home page, then internal links whose path contains about / contact / service / product / company / career / team
  (also Bangla "আমাদের", "যোগাযোগ") up to `max_pages_per_site` (default 4). Parser removes scripts, forms and hidden elements and
  extracts emails (text + `mailto:`), phones (BD-shaped regex plus a generic one), social profile links, title, description.
* Rule facts (keyword hits, contact data) and optional AI facts. **Approved-facts discipline is already strong**: an AI fact
  survives only if its evidence excerpt is found on a fetched page (`verified_ai_facts`), inferences are stored separately and
  never scored, and untrusted page text is wrapped (`UNTRUSTED_RULES`).

Gaps:
* The research parser does **not** read JSON-LD / schema.org, `<meta property="og:*">`, `tel:` links, WhatsApp `wa.me` numbers
  as phones, or `sitemap.xml`. (`directory_crawler` does read JSON-LD, so the code exists but is not shared.)
* Emails found on a page are not ranked (info@ vs a person) and not tied to a page, role or confidence; the first email wins
  where the prospect has none.
* No technology signal (CMS, ecommerce platform, analytics, WhatsApp widget) and no company signal (headcount, branches,
  registration number, founding year) beyond keyword rules ("branch", "outlet", "since 19xx").
* No waterfall: each field has one origin and the first value wins ("fill gaps only"). There is no per-field confidence and no
  rule for choosing between conflicting values from two sources, though `provenance_json` keeps the origin of each field.
* Social links are collected (up to 10) but not verified, normalised per network, or used (no LinkedIn company id, no Facebook
  page id).

### 2.4 Crawler behaviour and safety (`research/url_safety.py`, `runner.py`)

Strong: http/https only, ports 80/443/8080/8443, public addresses only (loopback, private, link-local, CGNAT, metadata
addresses blocked), connect to the checked IP with SNI/cert check (DNS rebinding safe), manual redirects each re-validated,
size/time/redirect/content-type bounds. This is a good SSRF defence and is already the shared fetcher.

Weaknesses found in the code:
1. **robots.txt is checked once, for the home page only** (`_robots_allow(home, ...)`). The contact/about pages the crawler then
   fetches are never tested against the rules, so a site that disallows `/contact` is still read. (`directory_crawler` does it
   per URL, so the correct pattern exists.)
2. **Any robots.txt fetch error counts as "allowed"** (`except FetchError: return True`). RFC 9309 says 4xx means "no rules" but
   a 5xx or timeout means "assume disallowed for now". A site returning 503 for robots.txt is crawled.
3. No `Crawl-delay`, no pause between pages of the same site in research (the directory crawler sleeps at least 1 s).
4. No response cache and no revisit rule beyond `REPORT_VALID_DAYS = 180` on the report; "Research again" refetches everything.
5. No JavaScript rendering: single-page sites (common for small Bangladeshi businesses on Wix or React) yield an empty text and
   a "Partial" report. This is a real cost to quality, but adding a headless browser raises risk and cost; defer.
6. User-Agent comes from platform settings (default `ReckonSalesAgent/1.0`) without a contact URL, which responsible crawlers
   usually add.

### 2.5 Dedupe and merge

* Staged and explainable (`discovery/dedup.py`): same source and external id, same domain, same normalised phone, same
  normalised name + city. Fuzzy name (>= 0.9) in the same city is only **flagged** (`possible_duplicate_of`) for a person.
  Data-quality agent also flags same phone, email or domain.
* Gaps: the fuzzy match loads at most 500 same-city prospects per new record and compares in Python (O(n) per record, silent
  miss beyond 500); there is no blocking key, no address or geo-distance comparison, no name token handling for Bangla/English
  transliteration ("আল-আমিন ফার্মা" vs "Al Amin Pharma"), no stripping of legal suffixes in matching across languages (check
  `normalize_name`), and nothing compares by social profile or place id across providers.
* Merge (`crm_sync.review`, action merge) fills **empty** fields on the target and marks the loser `Merged`; it does not move
  provenance, sources, notes, research reports, tags or CRM links; there is no unmerge and no merge preview.
* `normalize_phone` is **Bangladesh-first**: a number starting with `0` is rewritten to `+880…` regardless of country. For a
  global campaign a UK "020…" or Indian "09…" number would be corrupted into a Bangladeshi one and then dedupe against real BD
  numbers. The default country must come from the campaign/market.
* Data-quality `scan` pulls up to 20,000 prospects per Company into memory on each run; fine now, not for very large Companies.

### 2.6 Data quality and verification

* **Email**: built-in check (syntax, reserved/disposable domains, role mailbox such as info@, typo domains such as gmial.com,
  MX lookup) in `campaigns/verify.py` and `verify_service.py`, daily recheck, optional ZeroBounce for mailbox-level checks,
  hard-bounce suppression. Good for a first line. Missing: catch-all detection and SMTP-level probing without a provider
  (deliberately avoided; keep it that way), verification status shown on the review queue.
* **Phone**: normalisation only. No validity (libphonenumber), no line type (mobile vs landline), no WhatsApp reachability, no
  DND/registry check. For Bangladesh, mobile prefix rules (013-019) are partly in the regex only.
* **Identity**: confidence score from independent origins is a good idea and rare in this class of product; surface it more.

### 2.7 Scoring and qualification

* `qualification/scoring.py` (score-v1): deterministic, versioned, explanation and unknowns saved, weights per profile, a
  negative-signal halving, thresholds per profile. `ai_assessment.py` adds an AI fit opinion kept separate. `probability.py`
  is a logistic model shrunk toward the Company's own conversion rate per fit band (weekly `recalibrate_all`).
* "Import from won CRM deals" in Lead Finder seeds best customers (text), so the groundwork for ICP learning exists.
* Gaps: the score cannot say "what changed the score" between two runs; the logistic weights are fixed constants (only the
  band calibration learns); no ICP lookalike (features of won vs lost deals such as industry, city, size words, source);
  `need_signal` is a count of rule hits, so it rewards keyword stuffing on a website; scoring ignores identity confidence
  and email quality (a lead with a dead email and one real mailbox can score alike).

### 2.8 Consent and suppression

* Suppression list (`Sales Suppression Entry`, `campaigns/suppression.py`) checked at prospect creation (marks
  `do_not_contact`, contactability Suppressed) and again by campaigns before sending.
* Inbound: forms record consent source and time, double opt-in default, per-form and per-address rate limits, honeypot, same
  "thank you" for opted-out people, separate SMS/WhatsApp boxes. Meta/LinkedIn forms record the form as consent source.
* Discovered (cold) B2B leads are not "consented"; they are contactable only through the campaign path that applies approval,
  sending windows, limits and unsubscribe. Good. There is no per-country lawful-basis field: nothing says "legitimate interest,
  EU/UK sole traders excluded". `retention_until` purge exists for source-restricted fields only; there is no generic
  right-of-access/erasure workflow for a discovered person, and no "where did you get my data" notice at first contact (the
  campaign footer is the only place).

### 2.9 Capture forms and landing pages

Real and careful (`campaigns/capture*`, `api_capture.py`, `www/f.*`, `www/l.*`, `js/rsa_form.js` with shadow root, allowed
origins/CORS per form, tags, redirects). Gaps: no UTM/referrer/campaign capture fields on the prospect (`signup_form` only), no
A/B, no CAPTCHA option beyond a honeypot (rate limits cover most), no webhook-to-CRM-lead creation (a form signup becomes a Sales
Prospect person, not a CRM Lead, until someone approves/qualifies; check against the speed-to-lead path used for Meta).

### 2.10 CRM write-through and Company scoping

* Tenant = Frappe `Company`, resolved on the server (`tenant.current_company`, `crm_tenancy.py`, `rsa_company` custom field on
  CRM Lead and Organization). Every query in the code reviewed filters on `company`. `sync_to_crm` runs only on approve, fills
  empty CRM fields only, finds an existing lead by email / organisation / phone / domain before creating.
* **Consequence of the field policy:** Places-sourced fields are `crm_sync: false` and kept 30 days, so an approved Places lead
  **cannot become a CRM Lead until website research has re-established the business name** ("the business name is only held
  temporarily under the source's terms"). That is a deliberate legal choice; it is also a user-visible friction (an approved
  lead that quietly does not appear in the CRM). The UI says it in a message, but there is no queue "approved but not in CRM, because...".

### 2.11 Usage, limits and cost

* Per-Company monthly limits: Discovery Result, Research Page, AI Call (+ messages, support AI) via `usage.reserve/remaining`.
  Platform provider budgets per family per month. Reservation for discovery happens **after** the records were fetched
  (`reserve(..., len(records))`), so the provider cost is paid even when the limit would stop storing; and the limit is
  checked at query start, not per record.
* No cost accounting in money (cost per lead, cost per qualified lead, per source) - only counts. No tenant-visible per-source
  spend.
* Places pricing as read on 2026-12-14 (Google pricing page): Text Search **Enterprise** $35 per 1,000 calls with 1,000 free per
  month; Pro $32 per 1,000 with 5,000 free; IDs-only free. Asking for website/phone/rating forces Enterprise. Each call returns up to 20 places, so about
  $1.75 per 1,000 results at list price, before the free allowance. This is cheap; the bigger cost is paid scraper vendors and AI.

### 2.12 Lead Finder UI and review queue

* Lead Finder Studio (`page/lead_finder`, 725 lines) is a five-step wizard: business -> source -> who to find -> campaign &
  schedule -> launch, with AI market brief, bilingual keyword suggestions, source readiness badges, worker-online indicator.
* Prospect Review (`page/sales_review`, 118 lines): filters only by review status and qualification; 50 rows a page; ordered by
  deal probability; bulk approve/defer/reject and "research again"; shows identity %, possible duplicate, evidence link.
* Gaps: no filters by source, city, industry, score range, has email/phone, verification state or campaign; no sort choice;
  no map or area view; no side-by-side duplicate merge; no inline edit; no bulk tag/assign/add to campaign/list; no
  explanation panel (score explanation exists in data, shown only through the report); no "why was this excluded" view for
  foreign/excluded records skipped in the runner (they vanish silently).

### 2.13 Failure handling

Good: crash guard marks job Failed with code and the traceback goes to Error Log; permanent vs transient errors; per-record
savepoints; provider messages redacted of secrets; Maps blocks (CAPTCHA/consent) stop the run with a readable error;
notification when a capture finishes. Missing: a dead-letter list of failed queries to retry individually, alerting when a
connector's yield suddenly drops to zero (selector or API change), circuit breaker per provider, dashboards of yield per
source/query.

---

## 3. Strengths, gaps and risks

| # | Area | Strengths | Gaps | Risks |
|---|---|---|---|---|
| 1 | Sources | Official Places connector; Brave corroboration; permitted-directory crawler; inbound forms/Meta/LinkedIn | No OSM, registries, other directories, Sheets, extension; Places capped at 60 per query with no tiling | Three Google-scraping vendors plus a Playwright browser connector sit beside the official API |
| 2 | Terms of Google content | Field policy keeps most Maps fields 30 days and out of the CRM | Policy is stricter than a ban on storing business names/addresses requires only if retention is truly 30 days; the Maps scrapers are covered by one "vendor accepts responsibility" checkbox | A tenant or the vendor can be blocked or sued; the box moves risk, it does not remove it |
| 3 | Crawling | Shared SSRF-safe fetcher; directory crawler obeys robots per URL with delay | Research robots check is home page only and fails open on 5xx/timeouts; no crawl-delay; no cache | Reading disallowed pages; reputational complaints |
| 4 | Enrichment | Evidence-checked AI facts; identity confidence; provenance per field | No JSON-LD in research, no tech/company signals, no waterfall or per-field confidence | Low yield of emails; first-value-wins keeps wrong data |
| 5 | Dedupe | Staged, explainable; fuzzy flagged not merged | 500-row ceiling; no Bangla-English matching; weak merge (no unmerge, no history) | Silent duplicates inflate counts and double-contact people |
| 6 | Phone | Normalised to E.164 for BD | BD-only normalisation, no validation or line type | Global campaigns corrupt numbers |
| 7 | Scoring | Deterministic, versioned, explained, calibrated by outcomes | No learned ICP, ignores contact quality and identity confidence | Keyword stuffing; stale weights |
| 8 | Consent | Suppression at creation and send; double opt-in forms; approval boundary | No lawful-basis field, no erasure/access workflow for discovered people | Data-protection complaints (GDPR for EU/UK targets; Bangladesh law still settling) |
| 9 | Company scoping | Server-side tenant; every query scoped | Approved lead may not reach CRM (policy) without clear queue | Confusing UX more than a security risk |
| 10 | Limits and cost | Per-Company counts; provider monthly caps | No money cost view, no pre-run estimate, reservation after fetch | Surprise provider bills |
| 11 | UI | Guided wizard, bilingual, readiness badges | Thin review queue: few filters, no map, no bulk tag/list, no merge UI | Reviewers cannot keep up as volume grows |
| 12 | Failure | Checkpoints, savepoints, clear provider errors | No dead letters, yield alerts, circuit breaker | A silent source change looks like "no leads" |

---

## 4. Ranked enhancement list

Scale: **Impact** H/M/L on lead quality, volume or safety. **Effort**: S (< 3 days), M (1-2 weeks), L (> 2 weeks) for one engineer.
**Risk**: legal/security/regression risk of building it. **Owner?** = needs an owner decision before work starts (see section 5).

| Rank | Enhancement | Impact | Effort | Risk | Owner? |
|---|---|---|---|---|---|
| 1 | **Crawler hardening:** robots.txt per URL for research (reuse the directory-crawler logic), fail closed on 5xx/timeouts, Crawl-delay, politeness delay, response cache (hash by URL, TTL 7 d), contact-info User-Agent | H | S | Low | No |
| 2 | **Shared structured extractor:** JSON-LD/schema.org (Organization, LocalBusiness, ContactPoint, sameAs), `tel:`, `wa.me`, og tags, social link normalisation per network, contact-page discovery, sitemap hint; one parser used by research and directory crawler; email ranking (role, person, domain match) | H | M | Low | No |
| 3 | **Country-aware phone and email handling:** default country from market, libphonenumber-style validation and line type, show email/phone status in the review queue, WhatsApp-capable flag from `wa.me`/click-to-chat only | H | S-M | Low | No |
| 4 | **Review queue v2:** filters (source, city, industry, score, contact quality, campaign), sorting, bulk tag / add to list / assign owner, score explanation drawer, duplicate side-by-side with merge preview and unmerge, "approved but not in CRM, why" tab, silently skipped records log | H | M | Low | No |
| 5 | **Official source: Places API hardening and tiling:** field masks by purpose (IDs only for discovery, Enterprise fields only on user-approved leads via Place Details), `locationBias`/`locationRestriction` rectangles to tile a city, region code from the campaign, tenant's own API key option, cost estimate before running | H | M | Low-Med | Yes (platform key vs tenant key, billing) |
| 6 | **OpenStreetMap / Overpass source** (ODbL; query by category + bbox, attribution, share-alike obligations for derived databases, respect the Overpass usage policy; self-host Overpass for volume): good for Bangladesh pharmacies, shops, clinics; carries phone/website/opening hours when mapped | M-H | M | Low-Med (ODbL attribution, share-alike) | Yes (accept ODbL, hosting) |
| 7 | **Bulk import v2** (CSV and Google Sheets, one mapper, preview with duplicate and suppression check, per-row error file, import as `Sales Prospect` with consent statement, resumable) | H | M | Low | No |
| 8 | **Chrome extension "Save to Reckon" (compliant path)** and `api_v1_leadcapture` endpoints | M-H | M-L | Medium (Google terms, store review) | **Yes** (see Phase B) |
| 9 | **Entity resolution v2:** blocking keys (domain, phone, name token, geohash), fuzzy name incl. transliteration, address similarity, graph merge candidates with confidence, merge that moves provenance, notes, reports and CRM links with undo | H | L | Med (wrong merges) | No |
| 10 | **Enrichment waterfall with confidence:** per-field candidates (value, source, observed-at, confidence), selection rules, optional paid providers behind adapters, conflict view | H | L | Med (cost, data licences) | Yes (which paid providers, budgets) |
| 11 | **Lead score v2 with explainability and ICP learning:** show per-factor contribution and change since last score; learn weights/lookalike features from won vs lost deals per Company (regularised logistic or tree, versioned, shadow mode first); include identity confidence and contact quality; guard against keyword stuffing | H | L | Med (must stay explainable, no black box) | No (policy yes: Company opt-in) |
| 12 | **Company registry source** (RJSC Bangladesh public search, OpenCorporates API for global): legal name, registration number, directors only where lawful | M | L | High (terms, personal data of directors) | **Yes** |
| 13 | **Territory and category campaigns:** Bangladesh division/district/upazila and ward-level gazetteer, category taxonomy mapped to Google types, OSM tags and Bangla/English keyword sets; global presets by country; automatic sub-area splitting when a query hits the 60-result cap | H | M | Low | No |
| 14 | **Lead source analytics and cost:** per source/query/campaign yield, duplicate rate, contact rate, qualified rate, cost per lead and per qualified lead, deals won by source; feed back into planner (stop low-yield queries) | M-H | M | Low | No |
| 15 | **Failure observability:** dead-letter queries with retry, per-provider circuit breaker, yield-drop alert, daily connector health check | M | S-M | Low | No |
| 16 | **Map view** in Lead Finder and review (points from permitted coordinates only: OSM or tenant-entered; Google coordinates only 30 days and shown on a Google map per policy) | M | M | Med (licence of map tiles) | Yes (tile provider) |
| 17 | **Data-protection workflow:** lawful-basis and country on prospects, "how we got your data" first-contact text, access/erasure request handler, retention schedule for all discovered personal data, EU/UK sole-trader exclusion switch | H (for global) | M | Low | **Yes** (counsel input) |
| 18 | **AI research with approved-facts discipline v2:** keep current evidence rule; add facts with page and offset, "approve this fact" step before any fact appears in outreach drafts, contradiction check between pages, prompt-injection regression set | M | M | Low | No |
| 19 | **Retire or fence the Google-scraping connectors:** keep the official API, remove or default-off the Playwright maps/search browser connectors and the vendor Maps scrapers pending counsel advice | H (risk removal) | S | Low | **Yes** |
| 20 | **JavaScript rendering for research** (sandboxed headless fetch only for sites that return an empty shell) | M | L | Med (SSRF, cost) | Yes |

Suggested order of delivery: 1, 2, 3, 15 (hardening, no decisions needed) -> 4, 7 (UI and import) -> 19 and 17 (after owner
answers) -> 5, 6, 13 (sources and territory) -> 9, 14 -> 8 (extension, after decision) -> 10, 11, 12.

---

## 5. Decisions the owner must make

1. **Google-derived scraping.** Keep, fence (default off, hidden from tenants) or remove: `google_maps_browser_experimental`,
   `google_search_browser_experimental`, SerpAPI/Scrapingdog/ScrapingBee/Apify Maps. Our recommendation: keep only the
   official Places API on by default and ask counsel before leaving the vendor scrapers on.
2. **Places API key model:** Reckon's platform key (Reckon pays and is the Google customer) or each tenant's own key (tenant pays and accepts the terms). Affects billing, quotas, and who is responsible for Google's terms.
3. **Places retention:** keep the 30-day window for all fields, or store only `place_id` (+ coordinates for 30 days) and fetch details when a person approves a lead.
4. **Data-protection posture:** which countries are in scope for outreach, whether EU/UK targets are allowed, lawful basis for B2B cold outreach, and who answers erasure requests (needs counsel; Bangladesh law was still being settled when this was written, please verify current status).
5. **OSM:** accept ODbL attribution and share-alike duties; self-host Overpass or use the public instance for small volumes.
6. **Registries and paid enrichment providers:** which to use and monthly budget.
7. **ICP learning:** may a Company's won/lost data train weights (per Company only, never across Companies)? Recommended: yes, per Company, opt-in, shadow mode first.
8. **Chrome extension:** build it, and in which scope (Phase B recommendation).
9. **Robots.txt policy:** fail closed on 5xx (recommended) and a visible "we crawl politely; contact us to opt out" page on the product site.
10. **Bangla scope:** Bangla keyword sets and Bangla review queue labels are already partly there; confirm Bangla for all new screens.

---

## 6. Risks that exist today and should be fixed first

1. Research crawler fetches pages robots.txt disallows (home-only check) and fails open on server errors. (Fix = rank 1.)
2. `normalize_phone` corrupts non-Bangladesh numbers that start with `0`. (Fix = rank 3.)
3. Google-scraping connectors rely on one "responsibility" checkbox. (Decision 1.)
4. Reservation of discovery usage after the provider call: a Company at its limit can still cost the platform provider spend for one query's worth of results. (Reserve before, release unused.)
5. Silent fuzzy-duplicate misses beyond 500 prospects per city. (Rank 9; interim: block by normalised-name prefix in SQL.)
6. Merge cannot be undone and drops provenance. (Rank 4/9.)

## 7. Verification note

This analysis comes from reading the code and docs; nothing was run on a bench and no tests were executed (consistent with
the "analysis only" instruction). Statements about CI or runtime behaviour are therefore from code reading, not from a run.
Pricing and policy figures cited here come from Google's public pages read on 2026-12-14; see the source list in
[chrome-extension.md](chrome-extension.md). The Google Maps Platform Terms of Service and Service Specific Terms pages could
not be fetched as text (they render client-side), so clause wording is taken from Google's Places policies page that quotes
them; counsel should read the primary terms.
