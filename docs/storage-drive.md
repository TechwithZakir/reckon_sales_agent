# Google Drive storage (Phase 2, Lane 1)

Code: `reckon_sales_agent/storage/`, `api_v1_drive.py`. Contract: `docs/architecture/contracts.md` section 6.

## Scope decision: `drive.file` only
`https://www.googleapis.com/auth/drive.file` lets the app see only files and folders it created, or that the person
opened with the Google Picker. It cannot browse or read the rest of their Drive, which is the minimum for ADR-004.
Consequences: (1) the default root is a new "Reckon Sales Agent" folder the app creates; (2) choosing an existing
folder needs the Google Picker (a later UI task) so Google grants the app access to it, otherwise `select_root_folder`
answers "cannot be found or opened"; (3) existing customer files are not readable unless picked. A broader scope is
used only with a written justification and owner approval. `drive_errors.py` never requests more.

## Owner setup in Google Cloud
1. Create a project, enable the **Google Drive API**.
2. OAuth consent screen: External, app name, support email, privacy policy URL, authorised domain. Add the scope
   `.../auth/drive.file` (non-sensitive: no Google verification review needed for this scope alone). Publish to production,
   otherwise refresh tokens expire after 7 days.
3. Credentials: OAuth client ID, type **Web application**. Authorised redirect URI:
   `https://<site>/api/method/reckon_sales_agent.api_v1_drive.oauth_callback`
4. In the app, open **Sales Agent Platform Settings > Google Drive**, paste the client ID and client secret, and save.
   The secret is stored encrypted. Sites that already use the site config keys `rsa_google_client_id` and
   `rsa_google_client_secret` keep working; values saved on the screen (both of them) take priority. Optional: `rsa_scratch_root` (default: system temp),
   `rsa_scratch_retention_hours` (24), `rsa_scratch_max_bytes` (2 GiB).

## How it behaves
* Tokens: encrypted Frappe Password fields (permlevel 1) on Media Storage Connection; never returned or logged.
* OAuth: signed state (Company, user, nonce) plus server-held nonce and PKCE verifier; one use, 10 minute life; must match the
  signed-in user and the Company resolved on the server.
* Every Drive file and folder carries the Company in `appProperties`; other Companies' ids are refused.
* Upload: idempotency key (stored hashed with the Company), read back from Drive, sha256 and size compared, then job
  state moves on. A bad copy is trashed so the retry makes a good one. The workspace is deleted only after that.
* Revoked or expired: connection flips to Revoked/Expired, uploads stop, the person is told to reconnect.
