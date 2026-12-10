# Canva development gate (RSA-801)

Date: 2026-12-10. Owner review required. Method: official Canva Connect documentation on canva.dev, read on this date.
No real Canva account or app was used yet, so everything below is "documented", not "tested".

## Decision proposed: CONDITIONAL GO
Build against a fake Canva client now (the same way Phases 3 and 4 started). Do not call the real Canva API until the
owner registers a Canva Connect integration and the open items in section 6 are answered.

## 1. What the documentation confirms
| Need | Documented fact | Source page |
|---|---|---|
| Sign-in | OAuth 2.0 authorization code with PKCE (S256). Client secret only from the backend. Refresh tokens are single use and rotate. | authentication |
| Scopes (explicit, write does not imply read) | `design:content:write` (create design, import), `design:content:read` (export), `design:meta:read` (design details), `asset:write` and `asset:read` (upload or read images), `profile:read`. | appendix/scopes |
| Create an editable design | POST /rest/v1/designs. Preset (doc, email, presentation, whiteboard) or custom size 40 to 8000 px. Can start from an `asset_id` (an image asset the user has in Canva). Returns `edit_url` and `view_url`. | create-design |
| Edit URL life | `edit_url` and `view_url` are temporary, valid 30 days, usable only by the user who made the request. Blank designs not edited within 7 days are deleted. | create-design |
| Bring a file in | POST /rest/v1/imports (design import job). Accepted types include pdf, pptx, psd, ai and others. Images and video are NOT accepted by import; images enter through the asset upload API. | design-imports |
| Export | POST /rest/v1/exports then poll. Formats pdf, jpg, png, gif, pptx, mp4, csv, html. mp4 has vertical 480p to 4k. Download URLs valid 24 hours. | create-design-export-job |
| Free plan limits | No lossless=false PNG and no transparent background on the Free plan; upscaling over 1.125x refused; `license_required` when a design uses premium elements that were not bought. | create-design-export-job |
| Rate limits | Create design, import, export: 20 requests per minute per user. Exports also 500 per 24 hours per user and 5,000 per 24 hours per app. Export polling 120 per minute per user. | each endpoint page |

## 2. How this maps to our flow (ADR-008)
1. "Edit in Canva" on an approved Media Studio image: our server downloads the approved file from the Company's Drive into the
   temporary workspace, uploads it to the user's Canva as an asset (`asset:write`), creates a design from that asset
   (`design:content:write`), stores only the design id and `edit_url` (Canva Design DocType), and discards the temp file.
2. The user edits in Canva. Nothing syncs.
3. "Bring back from Canva": explicit export job (`design:content:read`) as PNG or JPG (MP4 for video), download within
   24 hours to the temporary workspace, upload to Drive as a NEW Media Asset Revision, quality checks, approval.
4. Because `edit_url` expires after 30 days, the app must re-open the design by id (get design) to obtain a fresh link; it must
   never show a stored old link as if it still works.
Minimum scopes for the MVP: `design:content:read`, `design:content:write`, `design:meta:read`, `asset:write`, `profile:read`.
Not requested: comments, brand templates, folders, collaboration, `asset:read` (unless uploads need it).

## 3. Cost and tenancy
- Each Company connects its own Canva account (same model as Drive). Their Canva plan determines export quality and limits.
  We pay no Canva fee for tenant usage as far as the documentation states (no usage fees are mentioned; not confirmed in commercial terms).
- Limits are per user and per app: 5,000 exports per day across all tenants is a hard ceiling for the whole product.

## 4. Risks
- Medium: the platform is shared by all tenants through one Canva app, so the app-level export ceiling and any review outcome affect everyone.
- Medium: premium elements or Free plans make an export fail; the UI must explain this in plain words.
- Low: temporary URLs; handled by re-fetching.
- Unknown: see section 6.

## 5. Security rules for the build
Tokens encrypted per Company and never logged (same rules as Drive); PKCE and signed state with a one-time nonce; verifier kept on the
server only; exports are untrusted files and go through the normal MIME, size and quality checks before Drive; no silent
overwrite; no scraping or unofficial endpoints; Canva branding rules followed.

## 6. Open items the documentation did not answer (owner or Canva must confirm)
1. **Who may use a Connect integration.** The pages read cover apps that run inside Canva. They do not say whether a
   Connect-only integration used by many outside companies must pass Canva's public review, or whether it can stay private
   (the API reference page says private integrations are for a team on Canva Enterprise). This decides whether tenants on normal
   Canva plans can connect at all. **This is the main go or no-go question.**
2. Canva Developer Terms (not read): rules on storing exports outside Canva (we store in the customer's Drive) and on using
   Canva content with AI features (our quality checks are rule based today, no AI reads the content).
3. Privacy policy URL, terms of service and branding needed for review (not stated; same item as the Google app publishing).
4. Access and refresh token lifetimes (not stated as numbers).
5. Maximum import and asset upload file sizes (not found).
6. Service app scope names (table was empty); not needed for the user-authorised flow chosen here.

## 7. Owner actions needed before any real call
- Create a Canva developer account and a Connect integration (Canva Developer Portal), set the redirect URL for the sandbox,
  choose the scopes in section 2, copy the client id and secret into site config on the sandbox only
  (`rsa_canva_client_id`, `rsa_canva_client_secret`).
- Use a Canva account for tests and tell me its plan (Free, Pro, Enterprise).
- Answer item 6.1 by reading the Developer Portal's integration type options or asking Canva.

## 8. Result
Conditional go: the code can be built and tested with a fake client. Real use depends on item 6.1.
