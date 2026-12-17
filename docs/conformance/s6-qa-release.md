# S6 conformance: security, failure injection, observability, CI/CD, release

Status: complete for stream S6, nothing committed. Accepted deviation (ADR-010, CLAUDE.md): work goes straight to
main, no PRs or held branches; CI is the gate and is read after every push.

## Findings in files owned by other streams (ranked)
| ID | Where | Problem | Test |
|----|-------|---------|------|
| F-9 (FIXED) | `storage/service.py` `upload()` | `api.upload` is retried inside `_call` after a transient error without a new `find()`. If Google stored the file but the reply was lost, the retry uploads a second copy. | `test_failure_injection` (fixed, test now passes) |
| F-5 (FIXED) | `media/budget.py` | `reserve()` accepts a NaN estimate; `reconcile()` accepts a negative actual cost. | `test_security_controls` (fixed, test now passes) |
| F-8 (FIXED) | `media/service.py`, `runtime/media_node.py` | The execution `trace_id` is not passed to media jobs; each job mints its own id. | `test_observability_trace` (fixed, test now passes) |
| F-4 (FIXED) | `providers/llm.py` `untrusted()` | Only the exact lowercase closing tag is removed; case and spacing variants pass through. | `test_security_untrusted_input` (fixed, test now passes) |
| F-3 (FIXED) | `storage/drive_errors.py` `scrub` | Does not hide `sk-...` or `AIza...` key shapes. | `test_security_secrets_exposure` |
| F-7 (MITIGATED, JSON edit pending) | Sales Agent Settings, Sales Social Account, Sales Automation, Sales Webhook Subscription | Provider secrets are Password fields at permlevel 0. Frappe masks Password fields on every form and REST read; the clear value comes only from server-side `get_password`, and `test_no_whitelisted_function_returns_a_decrypted_password` proves no whitelisted function returns it. Still readable-by-role as masked values. Hardening needs a lead-owned DocType JSON edit: set `"permlevel": 1` on each Password field (the doctype already has a permlevel-1 System Manager row on Sales Agent Settings; add one to the other three) | `test_security_secrets_exposure` |
| F-6 (FIXED for external ids; rest reviewed) | Older doctypes with site-wide unique `idempotency_key` | The keys that came from something two companies can share (an inbound email's Message-ID: `received:` in `campaigns/engine.py`, `answer:` in `agents/engagement_agent.py`) now use `idempotency.scoped_key(company, ...)`. Keys built from Frappe document names (`campaign.name:prospect.name`, `member.name:step`, `automation:prospect`, `hot_task:member`, `call:task:outcome`) are unique per company by construction. Not changed: `email_event:{provider event id}` in `agents/engagement_agent.py` (the id is the provider's own, unique across accounts) and `conversations/intake.py` (already carries the company). | `test_security_idempotency_keys` |
| F-10 (fixed: listed in COMPANY_DOCTYPES) | `constants.COMPANY_DOCTYPES` (lead) | `Media Publication` has a `company` field but is not listed, so the tenant hooks do not reach it. | `test_security_tenant_matrix` (fails until fixed) |

## Registrations for the lead
`constants.ALLOWED_PAGES += "operations-dashboard"`; sidebar entry; scheduler cron for
`reckon_sales_agent.observability.alerts.check` (every 15 minutes); `release_manifest.json` in `.gitignore`.
Site config: `rsa_alert_thresholds`. No migrate patch needed (standard Page JSON only).

## Unverified
Queue source (`get_queues`), Error Log SQL and Drive snapshot queries have not run on a bench. CI actions are pinned to
version tags, not commit SHAs. `cyclonedx-py`, `pip-audit` flags are unverified until the first CI run.

## Blueprint 11, 12, 13 conformance
| Blueprint | Requirement | Status | Evidence |
|---|---|---|---|
| 11 | Roles and ownership per stream, lead-owned shared files | Met | `CLAUDE.md`, `.github/CODEOWNERS` (extended for scripts, observability, security/release docs) |
| 11 | Mandatory coding rules (tenant from server, no tokens in logs, typed contracts, Drive-only media) | Met, tested | `tests/test_security_*.py`; known gaps F-3 to F-10 above |
| 12 | Feature branches and pull requests | **Accepted deviation**: owner's rule is push to main | CI is the gate; PR template kept for if a PR is ever opened |
| 12 | Required CI checks | Met on main by convention | `ci.yml` jobs: unit (3 Python versions), secrets, dependencies, bench |
| 12 | Branch protection / required reviews | Not enforced (no PRs) | CODEOWNERS only takes effect with branch protection |
| 12 | Risk policy: high-risk paths get review | Partly | CODEOWNERS plus lead review; not enforceable without PRs |
| 13 | Environments: sandbox (erpdev.reckon.tech) and production (app.reckon.tech) | Met | `docs/runbooks/deployment.md`, sandbox first |
| 13 | CI/CD: lint, tests, security scans, migrate on real bench | Met | `ci.yml` (second migrate, import of every module added) |
| 13 | SHA-pinned actions | Not met: tags only, SHAs could not be verified offline | Pin before first production use of Actions secrets |
| 13 | Deployment controls: backup first, migrate only sites with the app, manifest, rollback, smoke | Written, **never executed** | `scripts/release.sh`, `rollback.sh`, `smoke_test.py`, `restore_drill.sh`, `load_test.py` |
| 13 | Restore drill | Script written, no drill run | `docs/runbooks/backup-restore.md` |
| 17.5 | Acceptance steps | Mapped | `docs/release/acceptance-17-5.md` |
