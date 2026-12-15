# "Save to Reckon" extension: QA record (sprint LC5)

Date: 2026-12-14. Tester: Claude (session LC5). Build under test: `extension/` at 0.1.0 plus the fixes listed in section 4.

## 1. How it was tested, and the limits of that

The unpacked extension **could not be loaded** in the built-in browser pane (it is not a Chrome with extension loading). So:

* `extension/dev/mock_server.mjs` (Node, no dependencies) implements `leadcapture-api.md`: `me`, `lookup`, `resolve` (three fake candidates, one
  already saved, one with HTML in its name), `capture` with `Idempotency-Key` replay and `409 idempotency_conflict`, `lists`, and the errors
  401, 403 `feature_off` / `quota_exceeded`, 429 with `Retry-After`, 409 `no_places_key`, 500, a dropped connection (`down`) and `lost`
  (the server does the work, then drops the connection, so the answer never arrives). It also serves the extension folder, a fake Maps-like page
  (`dev/pages/maps.html`, with decoy "secret" panel data) and a page with JSON-LD (`dev/pages/jsonld.html`).
* The **real** `popup/popup.html`, `popup.css`, `popup.js`, every file in `src/`, and the real `_locales` run unchanged in the pane. The manifest's
  extension-page CSP is sent as a response header (only `connect-src https:` became `'self'`, and `frame-src 'self'` was added for the shim's hidden iframe).
* `extension/dev/shim.js` is a thin `chrome.*`: `storage.local` / `storage.session` over page storage, `tabs.query` (from the page URL),
  `scripting.executeScript` (runs the real `readPage` inside a same-origin iframe of the test page), `permissions`, `i18n` (reads the real
  message files, including `$1` placeholders), and `runtime.sendMessage` that calls the **real `background.js` listeners**. `fetch` to
  `https://mock.example.com` is redirected to the mock server (the real code insists on an https address with a dot, so `localhost` is refused, which was also checked).
* Run it: `node extension/dev/mock_server.mjs 8765`, then open
  `http://localhost:8765/ext/popup/popup.html?tab=<page url>&title=<tab title>&page=</pages/jsonld.html>&lang=en|bn&perm=deny`.
  Control the mock with `POST /__mock/state` (`{"mode": "ok|feature_off|401|429|500|quota", "fail": {"capture": "down|lost"}, "places": false, "reset": true}`);
  `GET /__mock/state` shows every request received (method, function, `Idempotency-Key`, whether a cookie or token was sent, body).
* Screenshots are in `extension/dev/qa/` (small PNGs; they were taken during the run, `03` before the sticky-status fix).

## 2. Results

| # | Case | Result | Evidence |
|---|---|---|---|
| 1 | Connect with site address and token (typed with the keyboard, Enter to submit); popup shows "Saving to Acme Ltd" | Pass | `me`, `lists` called with `Authorization`; screenshot 01 |
| 2 | Token in `storage.session` by default (not in `storage.local`); "keep me signed in" puts it in `storage.local` only | Pass | page storage inspected both ways |
| 3 | Sign out (Enter on the button): session and local storage empty, queue gone, site access removed, token field empty | Pass | storage after sign-out: 0 keys; `permissions.remove` called |
| 4 | Bad input: `http://` address, address without a dot (`https://localhost`), token of the wrong shape, right shape but wrong secret (401) | Pass | each shows its plain sentence; nothing stored |
| 5 | Chrome refuses the site access | Pass | message shown, no request sent, nothing stored |
| 6 | Maps-style tab: `resolve` is sent only the tab address, title and name hint; three candidates appear; the Maps page is **never read** | Pass | `executeScript` never called on the Maps tab; candidate name `<b>Fresh</b> Corner & Co` shows as text |
| 7 | Pick a candidate and save: payload carries `place_id`, address, page URL, list, tags, note; **no** phone/website/email | Pass | request body in the mock log |
| 8 | Duplicate warning for a saved place; Save is refused until "Save it again anyway" is ticked; then the server's `duplicate` answer is worded correctly | Pass | screenshots 02, 03 |
| 9 | JSON-LD page: fields pre-filled (name, website, phone, email, address); edit; invalid phone blocks the save with a field message; fixed save sends `page_url` without query or hash and no `place_id`; the duplicate check by domain fires | Pass | mock log |
| 10 | Server down, then up: the save is queued ("No connection ..."), the footer says "1 waiting", **Send now** sends it with the **same `Idempotency-Key`**, one record | **Fail, fixed** | D1 below |
| 11 | Answer lost (server saved it, then dropped the connection): queued, resent with the same key, server answers `replayed: true`, **still one record** | Pass | record count 5 before and after; key identical in 3 attempts |
| 12 | 429 with `Retry-After: 120`: capture is queued, message "about 2 minute(s)", queue keeps the item | Pass | screenshot 04 |
| 13 | Press **Send now** while still limited | **Fail, fixed** | D2 below |
| 14 | 403 `feature_off`: "not turned on ... ask a manager" screen, token and queue kept, "Try again" works after the setting is on | Pass | screenshot 05 |
| 15 | 401 on entering: token and queue wiped, connect screen with the "connection has ended" sentence, site address kept | Pass | |
| 16 | 409 `no_places_key`: plain sentence, the person can type the details | Pass | |
| 17 | Bangla (`lang=bn`): connect screen, Save screen, labels, button, notice all in Bangla; no key shown raw; `$1` placeholders fill | Pass, with minor notes (section 5) | screenshot 06; every `en` key has a `bn` key with the same placeholders |
| 18 | Keyboard: Tab order Sign out, candidates (one stop, arrow keys choose), name, address, list, tag, suggestions, note, Save; Enter in the tag box adds a tag and does **not** submit; Enter on Sign out works; the tag chip has an accessible name | Pass | focus log |
| 19 | Network and code: every script, stylesheet and fetch is from the extension or the mock site; **zero** external requests; `credentials: "omit"`, `redirect: "error"`; the mock saw **no cookie** although the page had one; no CSP violation under the real policy; no `innerHTML` (static check) | Pass | `GET /__mock/state` log, `__shim.net`, `__shim.violations` |
| 20 | Long Save screen: is the message after pressing Save visible? | **Fail, fixed** | D3 below |
| 21 | `readPage` refuses Google hosts | Pass (unit test only) | new `tests/page_reader.test.js` |

## 3. Not verified (say so plainly)

* **A real Chrome install.** `chrome.storage.session` isolation from content scripts, the real `permissions.request` prompt, the MV3 service worker
  waking and sleeping (the queue flush on browser start), the toolbar popup size limits and Chrome's own CORS exemption for hosts with granted access
  were not exercised. The shim reproduces their behaviour as the code uses it; it does not prove Chrome's.
* **`activeTab` and `scripting.executeScript` in the real browser** (including pages Chrome refuses to inject into), and that `readPage` really sees a
  live page's DOM. The shim runs it in an iframe, whose `location` is `localhost`, so the Google-host guard was tested only by the unit test.
* **Chrome Web Store checks**: review, permission justification text, listing, icons at store sizes, the zip.
* **A real bench.** The mock follows the contract; the real `api_v1_leadcapture.py` was not run. See section 6 for what to check there.
* **A real Places key.** Candidates are invented. Nothing real was called.
* Windows high-contrast and screen-reader behaviour; only the accessibility tree and focus order were read.
* One load of the popup (right after a sign-out followed by a script-driven navigation) showed only the heading and never ran `init`;
  it did not recur in four later loads. It is most likely an artefact of the harness (navigating while the page was still loading) but was not proven.

## 4. Defects found and fixed in `extension/`

* **D1, Send now ignored the back-off.** After a failed save the item waits 30 seconds or more; pressing **Send now** after the connection
  returned did nothing and the status still said "No connection". Now the button forces a try (`flush` message with `force: true`, `flushQueue({force})`);
  it still stops at the first failure and keeps the idempotency key. Test added in `extension/tests/queue.test.js`.
* **D2, wrong message while rate limited.** **Send now** during a 429 said "No connection right now". It now says to wait about N minutes.
* **D3, status hidden on a long form.** The message ("Tick the box to save it again", errors, "Saved") sits at the top of the popup while the Save button
  is at the bottom, so on a short window it was scrolled out of sight. `#status` is now `position: sticky`.
* **D4, a refused token kept the site access.** After a wrong token, Chrome's host permission for the site stayed granted. It is now removed.

## 5. Open, minor (not fixed; for the extension owner)

* JSON-LD `addressLocality` goes into **Address**; **City** stays empty, so the name-plus-city duplicate check does not run on those pages.
* On a Maps tab with candidates but none chosen, Save still works and sends only the name (no `place_id`). Consider requiring a choice.
* The page line joins sentences with ". " also in Bangla (should be "।").
* "1 waiting item(s) sent" and "minute(s)" read clumsily; use plural-aware wording.
* The Bangla text still contains the English page name "Connect the Chrome extension" (correct only if the Desk page title stays English).

## 6. Backend notes for the lead (not edited; `reckon_sales_agent/` is out of this sprint's scope)

To check on a real bench against what the extension relies on:

1. **Error envelope on non-2xx.** The popup needs `{"ok": false, "code": ..., "error": ...}` with the right HTTP status (401, 403, 409, 429).
   A plain `frappe.throw` returns `{exc_type, _server_messages}` with no `code`; every 403 would then read as `feature_off`. Confirm each error path sets
   `frappe.local.response.http_status_code` and returns the envelope.
2. **`Retry-After` header on 429** must reach the browser (the extension prefers the header and falls back to `retry_after` in the body).
3. **Guest-allowed methods and cookies.** Send a request with a valid session cookie and a bad token: it must still be a 401, as the contract says.
4. **Replay after a lost answer.** `capture` run twice with the same key and body must return `replayed: true` and one record (the mock does; the server must too),
   and the same key with a different body must be `409 idempotency_conflict`.
5. **`resolve` with a candidate that is already saved** must set `saved` (the popup shows the warning from `lookup`, which it calls itself after the pick).
6. **Wrapping.** The extension accepts both `{"ok": ...}` and Frappe's `{"message": {"ok": ...}}`; keep one of them consistent.
7. **Preflight.** Extension pages with granted host access are exempt from CORS in Chrome; nothing is needed server-side, but confirm in the real browser run.

## 7. Real browser run (2026-12-14, lead session)

The unpacked extension was loaded in a **real Chromium browser** (Microsoft Edge 14x, headless, `--load-extension`; Chrome 159 branded builds no longer accept that flag, and the Playwright Chromium on the machine would not start). The mock server was reached over HTTPS through a self-signed proxy (`extension/dev/real_browser/proxy.mjs`, certificate made with `openssl` and not committed). The browser was driven over the DevTools protocol (`extension/dev/real_browser/drive.mjs`). Real: manifest and service worker loading, extension-page CSP, `chrome.storage.session` and `local`, `chrome.scripting.executeScript` on a live page, real `fetch` with `credentials: omit`, mouse events.

| Case | Result |
|---|---|
| Manifest accepted, service worker `src/background.js` runs | Pass |
| Connect: `me` and `lists` answered 200 with **no cookie**; token only in `storage.session`; site address, queue and remember flag in `storage.local` | Pass |
| Live page (JSON-LD test page): the popup read it with the real `scripting.executeScript`; name, website, phone, email, address **and City (Sylhet)** pre-filled (the LC5 minor item, now fixed) | Pass |
| Save: `lookup` then `capture` carried only the fields shown plus the page URL without query or hash | Pass |
| Server down: message "Saved on this computer and it will be sent later", footer "1 waiting to be sent" | Pass |
| Server back, **Send now**: the same `Idempotency-Key` was resent, answer 200, **one** receipt, queue empty | Pass |
| Permission prompt (`permissions.request`): in a headless browser it never resolves, so for these runs a **test copy** of the manifest listed the mock host under `host_permissions` | Not exercised for real |

Still not verified: the real permission prompt wording and flow, `activeTab` granted by clicking the toolbar icon, the toolbar popup size, branded Chrome, the Chrome Web Store checks, a real bench, a real Places key.

## Real sandbox run (erpdev, real Chrome, 2026-12-15)

| Case | Result |
|---|---|
| Unpacked 0.1.1 loaded in the owner's Chrome; Connect with an erpdev token | Pass (after the header fix below) |
| First attempt with `Authorization: Bearer`: every call 401 `AuthenticationError` from Frappe core | **Defect, fixed** in 6c170a3: token now in `X-Reckon-Token` |
| `me`, `lists`, `lookup` (by name+city and by domain), `capture` and an idempotent replay with the token | Pass (200; replay returned the same prospect) |
| Save from a business page (Singer Bangladesh Limited) arrived as Pending in Review new leads | Pass |
| Save from the erpdev settings page saved its page title as a business (PROS-001541) | **Defect, fixed** in 0.1.4: the popup refuses to save from the connected site |
| `resolve` for a Maps page without a Places key | Expected 409 `no_places_key` |
| Connection list shows use counts and last use (24 uses on the live connection) | Pass |

Added in 0.1.2: a short status code on connect failures. 0.1.3: no "keep me signed in" box (the token always stays until sign-out).
Still not verified: the real Places key, the Chrome Web Store checks.
