# S4 conformance: Canva (9), publishing (15.5, Phase 5), open-source reuse (10)

Design document: `docs/Extended_SalesAgent.docx`. Date of audit: 2026-12-13. Status values: done, partial, missing.
"Unverified" means the code is written and unit-tested against fakes but not yet run on a bench or against the real service.

## Section 9 Canva

| Section | Requirement | Status | Evidence | What S4 did |
| --- | --- | --- | --- | --- |
| 9 | Canva is optional and does not replace the core pipeline | done | ADR-008; nothing in the generation path imports `media/canva` | none needed |
| 9.1 | User generates an image; Media Studio makes an approved draft | done | `media/service.py` | none |
| 9.1 | "Edit in Canva" creates an editable design through the official API | done (unverified live) | `media/canva/designs.py`, `providers/canva.py`; `tests/test_canva_designs.py` | adapter re-checked against current docs (below) |
| 9.1 | Frappe stores the Canva design ID **and editor URL** | partial, by decision | design id stored; edit URL deliberately NOT stored: Canva says it is valid 30 days and only for the requesting user (docs 2026-12-13), so `get_edit_link` fetches a fresh one by id | kept (contract 14); test `test_canva_doctypes`, `test_canva_security.DesignFieldTests` assert no URL field |
| 9.1 | User edits in Canva; export is explicit | done | `ExportService.bring_back`; no sync code exists | none |
| 9.1 | Exported file is uploaded to the customer's Drive | done | `export.py` via `run_drive_stages`; `test_canva_export.py` | none |
| 9.1 | A new Media Asset Revision is created | done | `_commit_revision`; original untouched (test) | none |
| 9.1 | Quality checks and approval follow | done | `check_image`, revision `pending_approval` or `draft` if failed | none |
| 9.2 | No assumption of automatic sync; explicit export or import | done | no polling of designs, no webhooks | none |
| 9.2 | Export is a new revision, never a silent overwrite | done | `test_second_export_gets_the_next_number_never_overwrites` | none |
| 9.3 | Validate Connect API eligibility | partial | `canva-gate.md` item 6.1 is still open: whether an integration used by many outside companies must pass Canva review. Owner action. | restated in report |
| 9.3 | Verify OAuth flow, scopes | done on paper, **one bug fixed** | Canva documents `GET /asset-uploads/{jobId}` as needing `asset:read`; the frozen scope list lacked it, so every upload poll would have been refused for a connected tenant | `REQUIRED_SCOPES` (frozen five plus `asset:read`) now used by connect, refresh and the authorization URL; contract change requested |
| 9.3 | Verify design creation, editor URL | done on paper | `POST /v1/designs`: `type` optional, `type_and_asset` assumed, response `design.urls.edit_url` and `view_url`, `thumbnail` | adapter body is valid as written |
| 9.3 | Verify export formats | done on paper | png, jpg, mp4 (also pdf, gif, pptx not used) | none |
| 9.3 | Verify export/import behaviour | done on paper | job statuses `in_progress`, `success`, `failed`; error codes `license_required`, `approval_required`, `internal_failure`; URLs expire after 24 h | adapter matches |
| 9.3 | Verify commercial and account restrictions | missing | Developer Terms not read (gate 6.2), Free-plan export limits documented | list for owner |
| 9.3 | Verify rate limits | done | per endpoint limits recorded below; adapter honours 429 | export polling now backs off 1.5 s to 10 s (docs ask for exponential backoff) |
| 9.3 | Use official APIs only | done | `requests` against `api.canva.com/rest/v1` only | none |
| 8.4 | Canva design record: campaign, exported Drive file id, export revision, status | done (was partial) | `Canva Design` DocType | added `campaign` (copied from the asset when the design is made) and `exported_drive_file_id` (set when the export becomes a revision); `exported_revision`, `status` existed. Additive fields only: migrate-safe, no patch needed |

### Adapter re-verification (docs read 2026-12-13)

The old `canva.dev/docs/connect/` pages moved to `https://www.canva.dev/docs/apps/rest-apis/` ("Canva REST APIs").

| Item the previous developer listed as unverified | Finding | Change |
| --- | --- | --- |
| Profile endpoint | `GET /v1/users/me/profile`, scope `profile:read`, body `{"profile": {"display_name"}}`, 10 per minute per user | adapter was right; docstring updated |
| Export download hosts | docs only show the example `export-download.canva.com`; no contract | allow-list stays `.canva.com` plus site config `rsa_canva_download_hosts`; SSRF checks unchanged |
| Poll interval | no fixed number; "exponential backoff" | bring-back polling now 1.5 s growing to 10 s (120 polls per minute is the limit) |
| Retry-After | **not documented**; 429 body is `{"code": "too_many_requests"}` | adapter uses the header only if present, else 30 s capped at 120 s (already so) |
| Asset-upload shapes | `Asset-Upload-Metadata: {"name_base64"}` (name up to 50 chars), `Content-Type: application/octet-stream`, job `status` in_progress/success/failed, `error.code` file_too_big/import_failed/fetch_failed, poll `GET /asset-uploads/{jobId}` needs `asset:read`. Maximum file size not documented. | shapes were right; scope fixed |
| Token endpoint | Basic client auth, form body, `expires_in` (currently 14400 s), refresh tokens single use; revoke `POST /v1/oauth/revoke` form `token` | adapter was right |
| Webhooks | `collaboration:event` is the only webhook-related scope and is not requested; no export-completion or design webhook is documented | **no webhook handler built**: polling stays. (Another stream has a generic `api_v1_webhooks.py` with a `canva` entry that only acknowledges.) |
| Not checked | mp4 `quality` values (`horizontal_1080p`, `vertical_1080p`); multi-page exports return several URLs and only the first is used | open |

Canva rate limits recorded: asset upload 30 per minute, upload poll 180, create design 20, get design 100, profile 10,
export polling 120 (per user); exports 500 per 24 h per user and 5,000 per 24 h per app (gate doc).

## Section 15.5 and Phase 5 publishing

| Section | Requirement | Status | Evidence | What S4 did |
| --- | --- | --- | --- | --- |
| 15.5 | Distinguish draft, pending approval, approved, scheduled, sent or published, failed, cancelled | done | `media/publishing/states.py`; DocType `Media Publication` (adds the short in-flight state `publishing`) | new |
| 15.5 | Approval records who approved what, which revision, when | done | `approved_by/on`, `revision`, `revision_approved_by/on` (from Media Approval), content fingerprint; `test_approval_records_who_what_revision_and_when` | new |
| 15.5 | External publishing needs explicit policy checks | done | worker re-checks Company active, subscription, kill switch, vendor social switch, approver permission, approval still valid, fingerprint, account, daily limit; `Rechecks` tests | new |
| Phase 5 | Only an approved revision of the Company's asset can be published | done | `_approved_revision` needs version status `approved` AND an approve row in Media Approval; tests for unapproved, status without row, revoked after scheduling | new |
| Phase 5 | Reads file from Drive only if the channel needs bytes; never persists it | done | `_read_drive` through the workspace manager, released in `finally`; `StorageRuleTests` forbid File or file writes in the package | new |
| Phase 5 | Scheduling through enqueue or scheduler; worker re-checks | done (unverified on a bench) | `publish_due()` (to be registered), `run_publication` | new |
| Phase 5 | Idempotency per publication | done | key = hash of Company, asset, version, channel, account, text, link; atomic claim; duplicate-run and duplicate-create tests | new |
| Phase 5 | Plain-language errors; failure retry | done | typed errors only reach the UI; retryable errors back off 5 then 15 minutes, 3 attempts | new |
| Phase 5 | Metrics for monitoring | done | `publishing_metrics_snapshot()` in `media/publishing/service.py` | new |
| Phase 5 | Channels | partial, by decision | Facebook Page and LinkedIn through the existing clients (`agents/social.py`). **Instagram is refused with a plain message**: its API takes only a public image URL, which would need the picture outside the customer's Drive. | decision for the owner (below) |
| Phase 5 | Fake channel for the sandbox smoke | done | `FakeChannel`, enabled only with site config `rsa_publish_allow_fake`; channel "Fake (test only)" | new |
| 15.5 | Manager-only publish, schedule, cancel; Company from the server; rate limits | done | `api_v1_publish.py`; `test_publish_security.ApiTests` | new |
| 15.5 | Kill switch and daily limits | done | existing `Sales Agent Settings.kill_switch`; limit per Company and channel per rolling 24 h, `rsa_publish_daily_limit` (default 25) | new |

Known limits: a worker that dies after contacting the channel leaves an unknown outcome. The row becomes failed with a warning
and "retry" then asks the manager to confirm the post is not on the channel. Publishing without a bench is unverified:
`claim()` uses a row lock (`for_update`), `frappe.cache().lock`, and `frappe.db.set_value` on a Select that must match the DocType.

## Section 10 open-source reuse

| Section | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| 10.1 | Review SocialForge, Canva Skills, 37Studio | done | `skills/SOURCES.md` |
| 10.2 | Inspect LICENSE, record commit SHA, file headers, dependency licences, modified files, attribution, legal review | done | same file; SocialForge is **AGPL-3.0** despite MIT claims, so reference only |
| 10.2 | Do not copy AGPL code without a legal decision | done | nothing copied; `test_publish_security.StorageRuleTests` is unrelated, the register states "copied: none" |
| 10.3 | Source register with the listed fields | done | `skills/SOURCES.md` (entries), `THIRD_PARTY_SOURCE_REGISTER.md` (template, copied list: empty) |
| 10.1 | Application never depends on an upstream repository | done | no import or URL of any upstream in `reckon_sales_agent/` (grep) |

## Security and abuse tests (task 4)

| Case | Test |
| --- | --- |
| SSRF: lookalike hosts, userinfo trick, numeric hosts, mapped IPv6, rebinding on redirect | `test_canva_client.DownloadGuardTests`, `test_canva_security.UrlTrickTests` |
| Redirect refusal and bounded hops, no credentials sent | same; `allow_redirects` is always False |
| Token never logged | `test_canva_client.test_token_is_never_logged_or_in_errors`; publishing: `AdapterTests` (platform echoing the token is redacted: a real gap found and fixed) |
| OAuth state replay, tamper, wrong user or Company | `test_canva_oauth.StateTests` (existing) |
| Cross-tenant design access | `test_canva_export`, `test_canva_security.CrossTenantDesignTests` |
| Publishing without approval, revoked approval, foreign picture, foreign Drive file | `test_publish_service` (`CreateAndApproval`, `Rechecks`, `Failures`, `CompanyScope`) |
| Revoked Drive access during publish | `test_revoked_drive_access_during_publish_fails_plainly_without_posting` |
| API: methods, no Company parameter, roles, rate limits, plain errors | `test_publish_security.ApiTests` |
