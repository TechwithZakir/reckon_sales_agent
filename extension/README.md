# Save to Reckon (Chrome extension)

A small Manifest V3 extension. It saves the business on the page you are looking at to **your own** Reckon Sales Agent site,
with one click, by **reference**. Design and legal background: `docs/lead-agent/chrome-extension.md`. Server contract:
`docs/lead-agent/leadcapture-api.md`.

## What it does, and what it deliberately never does

| It does | It never does |
|---|---|
| On your click, reads the active tab's **address and title** (Chrome's `activeTab`). | Read the Google Maps place panel, results list or any Google page content. There is no content script. |
| On Google Maps: sends that reference to your site's `resolve`, shows up to 3 candidate businesses, you pick one. Your site looks the place up through the official Places API with your company's own key. | Scroll, paginate, open or visit tabs, run in the background on a timer, or capture more than one business per click. |
| On other sites: on your click only, reads JSON-LD business data and `mailto:` / `tel:` links, and puts them in a form you can edit field by field. | Run on Google hosts (the page reader refuses by itself). |
| Warns you before saving if the business is already in your CRM or on your do-not-contact list. | Send anything to a third party. Your own site is the only place it talks to. |
| Keeps up to 50 failed saves for up to 24 hours and sends them again later with the same idempotency keys. | Store page content. The waiting list holds only what you typed or confirmed. |

## Install (unpacked, for testing)

1. Open `chrome://extensions`, switch on **Developer mode**.
2. Click **Load unpacked** and choose this `extension/` folder (the one with `manifest.json`).
3. Pin the extension from the puzzle-piece menu.

No build step and no dependencies: the folder is loaded as it is.

## Connect

1. Ask a manager to switch on **Save to Reckon** for your company (Sales Agent Settings; the stored setting is `leadcapture_enabled`). Until then your site
   answers "not turned on" and the popup tells you so in plain words.
2. In Reckon open the Desk page **Connect the Chrome extension**, give the token a name (for example "Rahim's laptop") and
   copy the token. It starts with `rsl_` and is shown only once.
3. Click the extension, type your **site address** (for example `https://your-company.example.com`), paste the token, press
   **Connect**. Chrome asks to let the extension reach that one site; that is only so it can send your saves there.
4. The token stays on this computer (in the browser profile) until you press **Sign out** or a manager switches it off.
   The extension refuses to save a page of your own connected site (version 0.1.4), so a settings page is never saved as a lead.

Tokens last 90 days. A manager can switch a token off at any time; the popup then asks you to connect again.

## Use

1. Open a business page: a Google Maps place, or a company website.
2. Click the extension.
   * **Google Maps:** choose the right business from up to three candidates (or "None of these, I will type it").
   * **Any other site:** check and fix the pre-filled name, website, phone, email, address and city.
3. Optionally choose a campaign, add tags and a note.
4. Press **Save to Reckon**. If the business already exists you get a warning and must tick a box to save it again.
   New captures wait in your Reckon review list; a person approves them.

If you are offline, the site is busy (HTTP 429) or it fails (5xx), the save waits on your computer and is sent later. The
footer shows how many are waiting and has a **Send now** button. Saves count against your company's Discovery quota.

## Sign out

**Sign out** (top right) deletes the token, the site address, the waiting list and your preferences from this browser, and
gives back the site access Chrome granted. Do this on shared computers. A token that your site rejects (expired, revoked) is
removed automatically together with the waiting list.

## Languages

English and Bangla (`_locales/en`, `_locales/bn`). The extension follows Chrome's display language.

## What it sends to your site

Only to `https://<your site>/api/method/reckon_sales_agent.api_v1_leadcapture.<function>` with
`X-Reckon-Token: rsl_...` and **no cookies**: the address and title of the page you clicked on (query strings and
`#fragments` removed; for Maps only a few reference parameters are kept), and the fields you see in the form. No analytics, no
browsing history.

## Files

```
manifest.json          MV3, permissions activeTab, scripting, storage; optional site access granted at connect time
src/background.js      service worker: sends the waiting list on browser start, handles sign-out
src/api.js             the only code that calls the network (fetch, no cookies, no redirects)
src/urls.js            address and title parsing, site-address check
src/validate.js        field checks and the capture / lookup request bodies
src/jsonld.js          JSON-LD, mailto and tel reading
src/page_reader.js     the one function run in a tab, on click, never on Google hosts
src/queue.js, flush.js, retry.js, storage.js, i18n.js
popup/                 the screens (text is set with textContent only)
_locales/en, bn        all strings
tests/*.test.js        unit tests (node's built-in runner)
tools/static_check.py  the safety check (also run by tests/test_extension_static.py in CI)
tools/make_icons.py    regenerates the icons (standard library only)
STORE.md               Chrome Web Store submission text
```

## Develop and test

```powershell
node --test extension/tests/*.test.js
python extension/tools/static_check.py
```

`python -m unittest discover -s tests -v` runs the static check as well (and the node tests when `node` is installed).

The static check fails the build when permissions widen (`<all_urls>`, `tabs`, `cookies`, `webRequest`, `sidePanel`, host
permissions, content scripts, `externally_connectable`), when `innerHTML`, `eval`, `new Function`, inline scripts, remote
code, tab creation or scrolling appear, or when the English and Bangla files drift apart.

Rules for any change: render with `textContent` only; no third-party runtime libraries; no remote code; no content script;
one capture per click; never log or display the token.

## Status and open items

* **Counsel review of Google's terms is still open.** The reference design assumes that sending the page address and title
  as a lookup key is not "extraction" and that the Places API result is then used as licensed. That reading has not been
  tested with a lawyer. Do not publish beyond an unlisted/internal listing until it is. See `chrome-extension.md` sections
  1.1, 3.2 and 4.
* Owner defaults used: tokens last 90 days, unlisted store listing, captures count against the Discovery quota, off per
  company until a manager turns it on.
* Phase 2 ideas (side panel, user-paced multi-capture on permitted pages, OAuth) are not built.

## Local QA harness (not shipped)

`extension/dev/` holds a mock of the capture API, two test pages and a thin `chrome.*` shim so the real popup and service-worker code can be driven in an
ordinary browser tab. Start it with `node extension/dev/mock_server.mjs 8765` and see `docs/lead-agent/extension-qa.md` for the URL options and the last results.
It is excluded from the static check and from the store zip.
