# Security test matrix (blueprint 17.3)

| Area | Test file | What it proves |
|---|---|---|
| API surface | `test_security_api_surface.py` | No endpoint takes a company from the browser; methods declared; roles checked; guests only on webhooks |
| Tenant isolation | `test_security_tenant_matrix.py` | Every company DocType is in the tenant hooks; links to another company are refused; secrets are Password fields |
| Outbound requests (SSRF) | `test_security_ssrf_outbound.py` | Customer-chosen URLs go through `url_safety`; redirects, private IPs, rebinding refused. Modules calling fixed provider hosts are listed in `FIXED_HOST` |
| Secrets | `test_security_secrets_exposure.py` | No token or signed URL in logs, errors or responses |
| Untrusted input | `test_security_untrusted_input.py` | Page, upload and email text is data; hostile images and file names are contained |
| Controls | `test_security_controls.py` | Approval policy, budget, revoked Drive, no permanent local media |
| Failure injection | `test_failure_injection.py` | Recovery with no data loss and no duplicate spend |

Adding code: a new whitelisted function, DocType, outbound HTTP module or model-calling module that is not covered fails
these tests on purpose; follow the message to register it.
Known gaps are `expectedFailure` tests; when one is fixed it flips to "unexpected success": remove the decorator.
CI also runs `scripts/secret_scan.py`, `pip-audit`, a licence check and writes an SBOM.
