# Google and Canva app set-up and verification (owner checklist)

Status: prepared 2026-12-13 by stream S5. Written from the app's code and from Google's and Canva's documentation as known
at that date. The Google console screens change often, so check each field name against the live console before
you rely on it. Nothing here has been submitted. The privacy policy and terms (`/privacy-policy`, `/terms-of-service`) are
plain-language drafts that match what the app does; **they need the owner's legal review before they are submitted**.

`<site>` below means the public address of the production site, for example `https://sales.example.com` (use the real one).
Everything under "values to type" is exact.

## 1. What the app asks Google for

| Item | Value |
|---|---|
| OAuth client type | Web application (one client for the whole platform; every business connects its own Drive) |
| Scope | `https://www.googleapis.com/auth/drive.file` only |
| Scope class | **Non-sensitive** (Google lists `drive.file` under non-sensitive scopes: access only to files the app creates or the user opens with it) |
| Sign-in flow | Server side, authorisation code with `access_type=offline` and `prompt=consent`, signed one-time state |
| Redirect URI | `<site>/api/method/reckon_sales_agent.api_v1_drive.oauth_callback` |
| Folder chooser (optional) | Google Picker, opened in the browser with a short-lived browser-side permission for the same `drive.file` scope |
| Data stored | Refresh token (encrypted, per business), Google account name shown on screen, root folder id, file ids. No file contents |

The app never requests `drive`, `drive.readonly`, `drive.metadata*`, `drive.appdata` or any Gmail, Calendar or Contacts scope.
If a later feature needs a wider scope, this document and the privacy policy must be updated first.

## 2. Google Auth Platform: Branding page

Console: Google Cloud, the project that owns the OAuth client, then **Google Auth Platform** then **Branding**.

| Field | Value to type |
|---|---|
| App name | `Reckon Sales Agent` |
| User support email | `info@reckon.tech` |
| App logo | A 120 x 120 px PNG or JPG, up to 1 MB, square, on a plain background (owner supplies; do not use Google's or Canva's marks) |
| Application home page | `<site>/` (must be a public page that describes the app and is on a domain you own) |
| Application privacy policy link | `<site>/privacy-policy` |
| Application terms of service link | `<site>/terms-of-service` |
| Authorized domains | The registered domain of `<site>` (for example `reckon.tech`), and any other domain used for the links above. Each must be verified in Google Search Console by the owner |
| Developer contact information | `info@reckon.tech` |

Notes: the home page, privacy policy and terms links must open without sign-in, be on an authorised domain, and the
privacy policy must name the app, say what Google data is accessed and how it is used and deleted (it does).

## 3. Google Auth Platform: Audience page

| Field | Value |
|---|---|
| User type | **External** (businesses outside the owner's Google Workspace) |
| Publishing status | Move from **Testing** to **In production** before real businesses connect. In Testing, sign-ins expire after 7 days and only listed test users can connect |
| Test users | Only needed while in Testing: the owner's own accounts |

Publishing with only non-sensitive scopes does not need Google's sensitive-scope review. Google may still ask for
**brand verification** (it checks the app name, logo and home page against the domain) because the app shows a name and a
logo on the consent screen; allow a few working days. Until that finishes the consent screen may show a warning.

## 4. Google Auth Platform: Data Access page

Click **Add or remove scopes**, tick the one scope below (it appears under **Non-sensitive scopes**), then **Update** and **Save**.

| Field | Value |
|---|---|
| Scope | `https://www.googleapis.com/auth/drive.file` |
| Sensitive / restricted scopes | None. No scope justification or demo video is needed for a non-sensitive scope |

## 5. Google Auth Platform: Clients page

Edit the existing Web client, or create one named `Reckon Sales Agent web`.

| Field | Value |
|---|---|
| Authorized redirect URIs | `<site>/api/method/reckon_sales_agent.api_v1_drive.oauth_callback` (exactly; also add the sandbox site's address if the sandbox uses the same client) |
| Authorized JavaScript origins | `<site>` (only needed for the folder chooser; no path, no trailing slash) |

Paste the client id and secret into **Sales Agent Platform Settings > Google Drive** (never into the repository). The
secret is stored encrypted. The older site config keys `rsa_google_client_id` / `rsa_google_client_secret` still work.

## 6. Folder chooser (Google Picker), optional

Without these three values the Drive page only offers "Use a new Reckon Sales Agent folder", which always works.

1. In the same Google Cloud project, enable **Google Picker API** (and keep **Google Drive API** enabled).
2. Credentials, **Create credentials**, **API key**. Restrict it: *Application restrictions* = Websites, allow `<site>/*`;
   *API restrictions* = Google Picker API. This is a browser key by design: it is public, which is why it is restricted.
3. Note the **project number** (Cloud console home, "Project number").
4. Set the site configuration:

| Key | Value |
|---|---|
| `rsa_google_picker_key` | the restricted browser key from step 2 |
| `rsa_google_app_id` | the project number from step 3 (digits only) |
| `rsa_google_client_id` | the Web client id from section 5 (already set) |

The server hands only these three public values to a signed-in admin or manager (`api_v1_drive.get_picker_config`). The
client secret and every token stay on the server. If the site sends a Content-Security-Policy, allow
`https://apis.google.com`, `https://accounts.google.com` and `https://www.google.com` for scripts and frames, and
`https://docs.google.com` for frames.

## 7. Verification steps (in order)

1. Publish the three public pages (`/`, `/privacy-policy`, `/terms-of-service`) on the production domain and open each while signed out.
2. Verify the domain in Google Search Console with the same Google account that owns the Cloud project.
3. Fill Branding (section 2), Audience (section 3), Data Access (section 4), Clients (section 5).
4. Click **Publish app** on the Audience page; confirm the status reads **In production**.
5. If Google starts brand verification, answer from the Verification Center: the app only uses `drive.file`, saves the business's own marketing pictures and videos into a folder the business chooses, and never reads other files. Link the privacy policy.
6. Test with a Google account that is not on the test-user list: connect, choose a folder, make a picture, see it saved, disconnect. Check the consent screen shows only the `drive.file` permission.
7. Record the result in `docs/architecture/CHECKLIST.md` (the lead owns that file).

## 8. Canva Connect (optional integration)

Canva works only when a person clicks "Edit in Canva" or "Bring back". The developer set-up happens in the Canva Developer
Portal (canva.dev) under **Your integrations**. See also `docs/architecture/canva-gate.md`.

| Field | Value to type |
|---|---|
| Integration name | `Reckon Sales Agent` |
| Integration type | Public (so any business can connect its own Canva account); a private integration only works for the owner's own team |
| Authentication | OAuth 2.0 authorisation code with PKCE (S256); the client secret stays in site configuration |
| Redirect URL | `<site>/api/method/reckon_sales_agent.api_v1_canva.oauth_callback` |
| Scopes | `design:content:read`, `design:content:write`, `design:meta:read`, `asset:write`, `profile:read` (the app's `CANVA_SCOPES`; nothing else) |
| Privacy policy / Terms URLs | `<site>/privacy-policy`, `<site>/terms-of-service` |
| Support / contact | `info@reckon.tech` |
| Website / description | `<site>/`: "Reckon Sales Agent helps a business make marketing pictures and short videos. Approved pictures can be sent to Canva to edit and brought back as a new version saved in the business's own Google Drive." |

Review: public Canva integrations are reviewed by Canva before other people can connect. Prepare a short screen recording
of "Connect Canva", "Edit in Canva" and "Bring back", and note that nothing syncs automatically and that the original
picture is never changed. Site configuration keys are those documented in `docs/architecture/canva-gate.md`. Until the
review passes, only the integration owner's own Canva account can connect.

## 9. Things only the owner can do

- Own the Google Cloud project, the Search Console domain verification and the Canva developer account.
- Legal review of both public pages (they are plain-language drafts, not legal advice). Points to check: the Google API
  Services "Limited Use" sentence, the statement that Reckon staff look at data only for support the customer asks for,
  retention wording, governing law, and the company's registered address (the pages give only the company name and `info@reckon.tech`).
- Decide whether `/privacy-policy` and `/terms-of-service` replace or sit beside the existing `/privacy` and `/terms`
  pages (those cover messaging and Meta data). Google and Canva should be given the `-policy` and `-of-service` addresses.
