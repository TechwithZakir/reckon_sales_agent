# ADR-008: Canva integration strategy

- Status: Conditional go (gate findings in docs/architecture/canva-gate.md, 2026-12-10; real use depends on Canva's rules for outside-company Connect integrations, gate item 6.1)
- Date: 2026-12-09
- Review date: 2027-03-09 (before Phase 5 starts)

## Context

Canva is an optional editing environment (blueprint 9). The repo has no Canva code. Facts about Canva Connect
(eligibility, scopes, design creation, export formats, rate limits, commercial terms) were not verified in this
audit and must not be assumed.

## Decision

1. Canva is optional and never required for the core generation pipeline. A tenant without Canva loses nothing.
2. **Gate first.** Before any build, a short technical spike verifies against official Canva documentation and a
   real test account: Connect API eligibility for this use, OAuth flow, required scopes, design creation, editor
   URL, export formats, import behaviour, commercial and account restrictions, rate limits. Results are written
   into this ADR (status moves to Accepted or Rejected).
3. **Explicit, not automatic.** Edits in Canva do not synchronise to Drive. The user chooses "Edit in Canva"; the
   app creates or opens a design through the official API; a Canva Design DocType (Company-owned) stores the
   design ID, editor URL, source asset and status.
4. **Export creates a new revision.** On an explicit export or import, the file goes through the normal Drive
   path (ADR-004: temporary workspace, upload, verify, commit) and becomes a new Media Asset Revision with a
   Canva design reference. The original revision is never overwritten. The new revision goes through quality
   checks and approval (ADR-007).
5. Canva OAuth tokens follow the same storage and logging rules as Drive tokens, per Company.
6. Official APIs and officially supported Canva skills only. No scraping or unofficial endpoints.
7. Canva usage is recorded in usage and cost records where the API or plan exposes it.

## Alternatives

- Build a custom in-app editor. Rejected: large scope, not a core differentiator.
- Automatic two-way sync Canva to Drive. Rejected: unreliable and hides revisions.
- Skip Canva. Possible if the gate fails; the pipeline does not depend on it.

## Consequences

- Positive: familiar editing without building an editor; clean revision history.
- Negative: dependence on Canva API availability, eligibility and plan limits; extra OAuth surface.
- Security: separate token storage per Company; no export without a person's action; exported files pass the same
  MIME, size and malware-aware checks as uploads (ADR-009).
- Migration: none until Phase 5. Phase 5 starts only after the gate passes.
