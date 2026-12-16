# Chrome Web Store submission text: Save to Reckon

For the unlisted listing (see "Listing steps"). **Not legal advice. Counsel review of Google's terms is still open**; do not
submit before the owner has the answer (`docs/lead-agent/chrome-extension.md` section 4). Copy each block into the matching
field of the developer dashboard.

## Name and summary

* **Name:** Save to Reckon
* **Summary (max 132):** Save the business on the page you are viewing to your Reckon Sales Agent. You press the button; nothing is read in the background.
* **Category:** Productivity. **Language:** English, Bangla.

## Single purpose

> Save the business on the page the user is viewing to the user's own Reckon Sales Agent site, when the user clicks the
> toolbar button and presses Save.

Nothing else is bundled: no ads, no analytics, no other features.

## Detailed description

> Save to Reckon adds one business at a time to your company's Reckon Sales Agent. Open a business page, click the
> extension, check the details, press Save. On Google Maps the extension does not read the page: it sends the page address
> and title to your own Reckon site, which finds the matching business through the official Google Places API with your
> company's own key, and you choose the right match. On other websites it reads the page's published business data
> (JSON-LD) and email and phone links, only after you click, and lets you edit every field. It warns you if the business is
> already in your CRM or on your do-not-contact list. Works offline: failed saves wait on your computer and are sent later.
> You need a Reckon Sales Agent account and a token from your company's Reckon site.

Do not describe it as a Google Maps scraper or "lead extractor" anywhere in the listing.

## Permission justifications

| Permission | Justification (paste into the dashboard) |
|---|---|
| `activeTab` | Lets the extension read the address and title of the current tab only after the user clicks the toolbar button, so it can send that reference to the user's Reckon site. No broad host permission is needed. |
| `scripting` | Used once per click, on non-Google pages only, to run a fixed function that reads JSON-LD business data and `mailto:`/`tel:` links so the form can be pre-filled. It never runs on Google hosts and runs no other code. |
| `storage` | Keeps the site address, the access token (kept in the browser profile until the user signs out; version 0.1.3 removed the "Keep me signed in" choice), the waiting list of failed saves (max 50, 24 hours) and the last list used. |
| Optional host permission `https://*/*` | Requested at connect time for the single origin the user types (their own Reckon site), so the extension can send saves there. Chrome shows the prompt; the extension does not hold it until then and releases it on sign-out. |
| Remote code | **No.** All code is in the package. Only data (lists, tags, candidates) is fetched from the user's own site. |
| Not requested | `tabs`, `cookies`, `webRequest`, `history`, `<all_urls>`, `sidePanel`, content scripts, `externally_connectable`. |

## Data disclosure (dashboard "Privacy practices")

| Question | Answer |
|---|---|
| Personally identifiable information | **Yes** (as typed or published by the user: business contact names, emails, phone numbers where the business is a person or sole trader). Sent only to the user's own Reckon site. |
| Authentication information | **Yes**: the access token the user pastes. Stored in the browser, sent only to the user's own site, never logged. |
| Website content | **Yes, limited**: page address, page title, and, on non-Google pages, published JSON-LD business data and `mailto:`/`tel:` links, read only on the user's click. |
| Location | No (map coordinates in a Maps address are part of the address the user is viewing). |
| Health, financial, personal communications, web history, user activity (clicks, keystrokes) | No. |
| Sold to third parties / used for unrelated purposes / used for creditworthiness or lending | **No** to all three. |
| Remote code | No. |

Certify: "I do not sell or transfer user data to third parties, outside of the approved use cases"; "I do not use or
transfer user data for purposes unrelated to my item's single purpose"; "I do not use or transfer user data to determine
creditworthiness or for lending purposes".

## Limited Use statement

Put this in the privacy policy page and in the listing:

> The use of information received from the browser by Save to Reckon will adhere to the Chrome Web Store User Data Policy,
> including the Limited Use requirements. Data is used only to provide the single purpose of saving the business the user
> chose to the user's own Reckon Sales Agent site. It is not sold, not used for advertising, not used for creditworthiness or
> lending, and not read by humans except as the user's own company staff using their own CRM, or where needed for security,
> to comply with law, or with the user's consent.

## Privacy policy

* **URL:** `https://<site>/lead-capture-privacy` (built in sprint LC4, still a draft pending counsel review; replace `<site>` with the
  production Reckon site and paste the final URL into the dashboard before submitting).
* It must say: who the controller is (the user's company) and the processor (Reckon Technologies Ltd.); what is sent (page
  address and title, form fields, token); where it goes (the user's own Reckon site only); retention (the user's CRM rules;
  the browser holds the waiting list at most 24 hours); how to delete (sign out, revoke the token, delete the record in the
  CRM, erasure request to the company); no analytics; Limited Use statement above.

## In-product disclosure

The connect screen states, before anything is collected: "When you press Save, this extension sends the web address and title
of the page you are on, and anything you type, to your own Reckon site. It reads nothing else from your browser." Keep this
wording (and its Bangla version) when changing the screen.

## Listing steps (unlisted)

1. Use a Chrome developer account with 2-step verification (the registration fee and review time are set by Google; check the
   [registration page](https://developer.chrome.com/docs/webstore/register) before planning dates). Decide who owns the account.
2. Run the checks: `python extension/tools/static_check.py` and `node --test extension/tests/*.test.js`.
3. Set the version in `manifest.json` (a higher number than any earlier upload). Zip the **contents** of `extension/` without
   `tests/`, `tools/`, `dev/`, `package.json`, `README.md` and `STORE.md`; `manifest.json` must be at the zip root.
4. Developer dashboard: **New item**, upload the zip.
5. Store listing: paste the name, summary, description above; screenshots (1280x800) of the connect screen, the candidate
   choice and the saved message; the 128 px icon from `icons/`; category and language.
6. Privacy tab: the single purpose, permission justifications, data disclosure and certifications above, the privacy policy URL.
7. Distribution tab: **Visibility: Unlisted**. Optionally restrict to testers or a trusted group first.
8. Submit for review. After approval, share the store link with customers who need it; a company may instead force-install by
   policy using the extension ID.
9. For each update: raise the version, repeat checks, upload the new zip. If a permission is ever added, re-review the
   justification table and the user-facing disclosure first (the static check will fail until `static_check.py` is changed on
   purpose).

## Before the first public release (open)

* Counsel reading of Google Maps Platform terms 3.2.3, the Service Specific Terms and the consumer Maps terms.
* Data-protection stance (controller/processor wording, countries, sole traders, Bangladesh law).
* Owner decision to move from unlisted to listed.
