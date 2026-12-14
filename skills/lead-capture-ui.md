# Save to Reckon: Desk page (Aura guide)

Sprint LC4. Page `lead-capture-tokens` (`page/lead_capture_tokens/`), in the sidebar under **Connect and settings > Chrome extension**.

## Shape
| Part | What | Server function |
|---|---|---|
| Switch | Company setting `leadcapture_enabled`, managers only, with the open-counsel-review note | `api_v1_leadcapture_admin.set_enabled` |
| Connect | label, then the secret shown once with Copy buttons, plus the site address | `api_v1_leadcapture.issue_token` |
| Table | label, owner, created, last used, ends, what it can do, status, Switch off | `list_tokens`, `revoke_token` |
| Switch off all | mine, or everyone's (managers) | `revoke_all` (one call per owner) |
| Usage | company counters against limits, plan allowance (managers) | `api_v1_leadcapture_admin.get_usage` |
| Status | enabled, can_manage, token_days | `status` |

## Rules that must hold
1. DOM is built with the `h()` helper and text nodes only. No `innerHTML`, `.html()` or template strings with server text.
2. The Company is never sent. The secret lives in memory only until the user hides it; it is never written to storage or the URL.
3. Reads are GET, writes POST. Server sentences are shown by Desk (`frappe.call` error handling).
4. Every label is `__("...")` with a Bangla row in `translations/bn.csv`; tests check this.
5. Public privacy page `www/lead-capture-privacy.html` is a draft pending counsel review; keep the Bangla half in step with the English.

## Recipe
New Desk page with a switch plus a table: copy this page's `h()` helper and `load()` pattern (fetch, then `render()` from scratch).
