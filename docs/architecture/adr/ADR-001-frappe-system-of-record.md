# ADR-001: Frappe is the system of record

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-06-09

## Context

The app is a Frappe app on a shared multi-tenant site. All 46 Sales Agent DocTypes, upstream CRM data, approvals
(fields plus fingerprints), usage (`Sales Usage Ledger`) and the audit trail (`Sales Agent Activity`) live in
MariaDB through the Frappe ORM, guarded by tenant hooks (`hooks.py`, `crm_tenancy.py`, `tenant.py`). The blueprint
adds an orchestration engine with its own persistence (checkpoints) and external storage (Drive), which creates a
risk of a second source of truth.

## Decision

Frappe is the only system of record for business data: tenants and users, leads, campaigns, content, approvals,
provider configuration, usage and cost, media metadata (including Drive IDs), execution records and audit.
Rules:

1. Agents and graph nodes read and write business data only through Frappe services or the Frappe ORM with
   permission and tenant checks (no direct SQL against other tenants' data, no side databases).
2. The orchestration engine may keep checkpoints, but a checkpoint is a recovery aid, never the answer to "what is
   the status of X". The status lives on the Frappe record.
3. Graph state holds references (record names, Drive file IDs), not business data, tokens or media bytes.
4. Drive and Canva hold files and designs; their identifiers and status are mirrored in Frappe.
5. New business data gets a DocType with a `company` field, registered in `constants.COMPANY_DOCTYPES`.

## Alternatives

- Let the graph store its own domain state (rich state in checkpoints). Rejected: a second database drifts, is
  invisible to Frappe permissions, and breaks tenant isolation guarantees.
- Event sourcing outside Frappe. Rejected: large rework and no benefit at current scale.

## Consequences

- Positive: one permission model, one audit trail, backups cover everything, existing code stays valid.
- Negative: graph nodes must make Frappe calls for state, which costs queries; services that call
  `frappe.db.commit()` (98 places) constrain transaction design.
- Security: tenant isolation stays enforceable by existing hooks and the CI `tenant_audit`.
- Migration: none for existing data. New DocTypes arrive through normal migrate patches.
