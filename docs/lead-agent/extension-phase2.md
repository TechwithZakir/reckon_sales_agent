# Save to Reckon: phase 2 design (compliant)

Phase 1 (on main): the user opens the toolbar popup on a page, the extension reads only what the user sees in the popup and what the page offers
as public structured data (schema.org JSON-LD) on the **user's own click**, looks the business up through the server-side Places connector, and saves a
reference. It never reads Google Maps result pages, never scrolls or paginates, and never stores Google content beyond a place ID.

Phase 2 keeps those rules. Nothing below reads a Google page.

| # | Feature | How | Rule it must keep |
|---|---|---|---|
| 1 | **Save a batch from a list the user chose** | Right-click menu "Save selected text as lead": the selected text (a name or a pasted list, up to 50 lines) is sent for lookup. | Only text the user selected; each line looked up server-side; capped; idempotent keys per line. |
| 2 | **"Already saved" badge** | Popup shows if this site's domain is already a prospect in the Company (server check by domain hash). | Domain only; no page text sent; no badge injected into pages. |
| 3 | **Note and tags at save** | Optional note (500 chars) and campaign/territory tag chosen from the user's own lists. | Data typed by the user. |
| 4 | **Review inbox in the popup** | Shows the count of Pending prospects and opens the Desk review queue. | Read-only counts, no page access. |
| 5 | **Offline queue v2** | Queue keeps order, shows each item's state, lets the user remove one, retries with backoff, stops after 3 days. | Same idempotency keys; token never in the queue. |
| 6 | **Per-site opt-in for read** | Optional host permission request per site (already so). Add "forget this site". | `activeTab` or runtime permission only; no `<all_urls>` at install. |
| 7 | **Bangla UI polish and keyboard use** | Complete `_locales/bn`, focus order, screen-reader labels. | Plain language. |

Not planned (would break the rules): reading Google Maps listings, automated scrolling, scraping search results, injecting UI into Google pages,
content scripts on all sites, bulk crawl from the browser, remote code.

Server work needed (not in this design's code): `get_domain_known(domain)` and a batch lookup endpoint, both in `api_v1_leadcapture.py` with the token
guards; a count endpoint for the review inbox.

Test plan: extend `extension/tests/*.test.js` and the real-Edge harness `extension/dev/real_browser/` (see `extension-qa.md` section 7). Store review
text and permission justification must be updated before publishing; publishing needs the owner's developer account.
