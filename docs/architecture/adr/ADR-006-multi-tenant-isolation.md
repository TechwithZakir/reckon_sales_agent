# ADR-006: Multi-tenant isolation (the existing Company-based model)

- Status: Accepted as a description of existing behaviour; extension rules proposed (Phase 0)
- Date: 2026-12-09
- Review date: 2027-03-09

## Context

This ADR documents what the code does today and sets rules for extending it. It does not introduce a new model.
Source files: `hooks.py`, `crm_tenancy.py`, `tenant.py`, `access.py`, `desk_guard.py`, `usage.py`,
`constants.py`, `saas_module.py`, and the external `reckon_saas_platform` (`tenant_security`, `saas`,
`tenant_audit`).

## Decision (the model)

1. **Tenant = Frappe `Company`** on one shared site. Users are bound to a Company through the platform's Tenant
   User Assignment; `tenant.current_company()` resolves it from the session via the platform's `require_tenant()`.
   Platform staff (`user_can_bypass_tenant`) may name a Company explicitly. The browser never supplies the tenant
   for an ordinary user.
2. **Sales Agent DocTypes** carry a standard `company` field and are listed in `constants.COMPANY_DOCTYPES`.
   `hooks.py` binds them to the platform's `get_tenant_owned_query` (list filtering) and
   `has_tenant_owned_permission` (document access). `tenant.validate_company_document` runs on `validate`:
   Company required and immutable, and `crm_tenancy.assert_links_in_company` rejects links to another Company's
   records. Guest system writes (unsubscribe links) take the Company from the related record, never the request.
3. **Upstream CRM and Frappe DocTypes** (`CRM Lead`, `Deal`, `Organization`, `Contact`, `File`, `Comment`, ...)
   get a server-managed `rsa_company` custom field and are scoped by `crm_tenancy` through
   `permission_query_conditions`, `has_permission`, `before_insert` binding and `validate`. Groups: DATA
   (strictly per Company; unowned records are invisible), MASTER (per Company plus shared read-only seeded
   defaults, names prefixed per Company so tenants may reuse names), CONFIG (site-wide, tenants read, vendor
   edits). Child tables follow their parent. A unit test keeps `hooks._CRM_SCOPED` in step with `crm_tenancy`.
   A `File` may sit in a folder that no Company owns (Frappe files every attachment under `Home/Attachments`); the
   folder stays read-only for tenants and the file inside stays private to its Company.
4. **Entitlement per Company:** `usage.assert_entitled(company)` (active `sales_agent` subscription or internal
   Company, and the agent enabled). Decided by Company, not user, because scheduler jobs run as Administrator.
5. **Desk containment:** `desk_guard` limits tenant users to `ALLOWED_PAGES` / `ALLOWED_DOCTYPES`; roles
   (`Reckon Sales Agent Admin/Manager/User`) come from role profiles via `access.sync_tenant_user_access`.
6. **Quotas and budgets are per Company** (`Sales Usage Ledger`, Company limits over platform defaults).
   Vendor-only records (`Sales Provider Usage`, platform settings) have no Company.
7. **Verification:** CI runs `reckon_saas_platform.tenant_audit.assert_scoped` for module `sales_agent`, the
   `ci_smoke.isolation` check and a Playwright isolation spec (e2e not in CI yet).

## Rules for extending

- Every new DocType has `company`, is added to `COMPANY_DOCTYPES`, and passes `assert_scoped`.
- Drive connections, media assets, execution records, model-registry tenant allowlists and Canva designs are
  Company-owned; a job's Company must equal its connection's Company, checked in code.
- Jobs and graph runs carry the Company name (the blueprint's `tenant_id`) and revalidate it (ADR-003).
- Whitelisted and guest endpoints derive the Company from the session or a record, and each new endpoint ships
  with a negative cross-tenant test.
- `ignore_permissions` is allowed for system writes only after the Company is resolved and validated, never from
  a request value.
- The platform's `tenant_security` API is a frozen contract; changes there need a coordinated release (it is
  unpinned in CI today).

## Alternatives

- Separate site or database per tenant. Rejected: a platform-level decision already made; the shared-site model
  underlies the existing SaaS platform.
- A new tenant DocType in this app. Rejected by the owner: duplicate of Company and of platform assignments.

## Consequences

- Positive: no new isolation code to trust; behaviour already covered by tests.
- Negative: isolation depends on the external platform module and on discipline at 121 `ignore_permissions` and
  18 guest endpoints; scoping silently turns off if the platform is not installed.
- Security: add cross-tenant tests for every new API and asset path; scan graph state for foreign Company data.
- Migration: none.
