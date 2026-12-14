# Blueprint 17.5 acceptance: how each step is proven

"Auto" means a unit test that runs in CI on in-memory fakes (real services, fake outside world). "Manual" means a
procedure to run on the sandbox (`erpdev.reckon.tech`) before a production release, with real Google and provider
test accounts. A release needs every Auto test green and every Manual step ticked and dated in the release notes.

| # | Step | Auto | Manual on sandbox |
|---|------|------|-------------------|
| 1 | User creates a campaign | `tests/test_acceptance_flow.py` (S1) | Create a campaign in the Desk UI |
| 2 | Research Agent discovers and researches prospects | `test_acceptance_flow.py` | Run discovery for one small company list |
| 3 | User reviews research evidence | `test_acceptance_flow.py` | Open a prospect, check sources are shown |
| 4 | Content Agent prepares campaign content | `test_acceptance_flow.py` | Read the draft; confirm it asks for approval |
| 5 | Media Agent generates a creative | `test_acceptance_flow.py`, `test_media_service.py` | Generate one picture with the sandbox provider key |
| 6 | Output is uploaded to the customer's Drive | `test_acceptance_flow.py`, `test_drive_upload.py`, `test_drive_pipeline.py` | Open the company's Drive folder and see the file |
| 7 | Frappe stores the correct Drive reference and metadata | `test_media_service.py`, `test_drive_acceptance.py`, `test_storage_invariants.py` | Compare the Drive file id and checksum on the asset with Drive |
| 8 | User approves the asset | `test_media_service.py` (approval), `test_security_controls.py` (only approval services approve) | Approve in the Approval Inbox; try as a non-manager (refused) |
| 9 | Canva editing works where enabled | `test_canva_designs.py`, `test_canva_oauth.py` | Connect a Canva development account, open a design |
| 10 | Exported Canva output is stored as a new Drive revision | `test_canva_export.py` | Export; see a new revision, the old one kept |
| 11 | Engagement and analytics records are available | `test_acceptance_flow.py` | Check the analytics page shows the sent campaign |
| 12 | Tenant isolation is verified | `test_security_tenant_matrix.py`, `test_security_api_surface.py`, `test_drive_*` per-company tests | Two test companies: company B cannot open company A's asset, job or Drive file by id |
| 13 | Usage and cost are recorded | `test_media_service.py` (budget), `test_security_controls.py` (budget bypass), `test_observability_metrics.py` | Compare the usage rows with the provider's dashboard for the test run |
| 14 | Temporary files are cleaned | `test_drive_workspace.py`, `test_drive_pipeline.py`, `test_failure_injection.py` | Check the media scratch folder is empty after the run |
| 15 | Failed jobs can be recovered | `test_failure_injection.py`, `test_drive_recovery.py` | Revoke Drive, approve a picture, reconnect, press Retry |

Known gaps (see `docs/conformance/s6-qa-release.md`): F-9 (a lost reply can create a second Drive file) and F-8
(trace id not carried to media jobs) are recorded as expected failures and must be fixed before step 7 and 15 are
claimed without exception. Publishing (S4) dynamic security tests are not written yet.
