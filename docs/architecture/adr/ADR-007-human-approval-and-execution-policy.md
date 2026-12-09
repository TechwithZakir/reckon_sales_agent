# ADR-007: Human approval and execution policy (builds on agents/policy.py and approvals.py)

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-03-09

## Context

`agents/policy.py` is a pure autonomy matrix: 15 actions mapped to (agent, rule) with `decide(action, context)`
returning `allow`, `needs_approval`, `defer` or `blocked`. Suppression, missing consent and the Company kill
switch block contact actions regardless of anything else; unknown actions need a person; approval is "a
permission boundary, not a confidence threshold". `agents/approvals.py` binds an approval to a SHA-256
fingerprint of the exact content, audience, channels and schedule, so changing any of them voids it.
`audience_grew_materially` forces re-approval. Social publishing and campaign sending already use these.
Approvals are fields on each content record (`approved_by`, `approved_on`, fingerprint). There is no approval
record DocType, no workflow pause/resume, and no revision concept.

## Decision

Keep `decide` as the single decision point and extend it; agents never bypass it.

1. **Everything external goes through `decide`.** Sending, publishing, launching, deleting, spending above a
   threshold, exporting from Canva into an approved set, and uploading brand-critical media each have a matrix
   entry. New media actions are added to `MATRIX` (for example `generate_media`, `approve_media_asset`,
   `publish_media`, `export_canva_design`), default `human_approval` where they reach outside the Company or
   spend material money.
2. **Approvals are bound to a revision.** For media, the fingerprint covers the Drive file ID, checksum and
   revision number; a new revision needs a new approval. Approver, time, revision and comments are recorded in a
   Media Approval DocType (blueprint 8.4); existing content keeps its fields.
3. **Workflow pause and resume.** A graph node that gets `needs_approval` interrupts the run (ADR-002) and the
   execution record shows `Waiting for approval` in the Approval Inbox. Resume is a Frappe action by a person
   with an approver role (`constants.APPROVER_ROLES`); the resumed node recomputes the fingerprint and calls
   `decide` again before acting. Rejection stops or routes to revise.
4. **Controls never overridden by a model.** Consent, suppression, kill switch, budget, entitlement and
   execution limits are checked in code on the server. Prompt text cannot change them.
5. **State machine.** Content states: Draft, Pending approval, Approved, Scheduled, Sent/Published, Failed,
   Cancelled (blueprint 15.5), applied consistently to the new media DocTypes.
6. **Audit.** Every decision writes a `Sales Agent Activity` row with agent, `policy_outcome` and trace ID
   (`correlation_id`, to be populated per ADR-003).
7. **Risk-based approval of spend.** A per-Company budget threshold above which a generation request needs
   approval before it starts, set in settings; defaults to approval required.

## Alternatives

- Let the graph framework own approval state. Rejected: Frappe is the record (ADR-001), and permissions live in
  Frappe.
- Confidence-based auto-approval. Rejected: contradicts the existing policy principle.
- A generic workflow engine (Frappe Workflow). Possible later for UI states; not needed to decide.

## Consequences

- Positive: one proven decision function covers old and new actions; approvals cannot go stale.
- Negative: more approvals in the user flow; need an Approval Inbox UI; tuning defaults per Company.
- Security: approvals require approver roles; the approver identity comes from the session, not the payload.
- Migration: existing approvals are untouched (an empty fingerprint means "approved before binding", as today).
