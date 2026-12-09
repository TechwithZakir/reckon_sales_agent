# ADR-004: Google Drive is the only persistent customer media storage

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-03-09 (after Phase 2)

## Context

Reckon must not become the permanent store of customers' generated media (blueprint 8, owner decision). The repo
has no media code today. Frappe `File` is used for connector attachments, import files and the social post image
(`agents/social_agent._image`), and `File` is tenant-scoped via `crm_tenancy`. The app has a pattern for tenant
OAuth tokens and refresh (`agents/social_connect.py`) and Password fields for secrets.

## Decision

1. All persistent customer media (generated images, videos, voiceovers, carousels, reference and brand assets) is
   stored only in the customer's own Google Drive, connected per Company by OAuth.
2. Frappe stores metadata and canonical references only: Drive file and folder IDs (never paths), checksum, size,
   MIME type, revision, generation job, provider, model, prompt version and approval status. DocTypes per
   blueprint 8.4: Media Storage Connection, Media Drive Folder, Media Asset, Media Asset Revision, Media
   Generation Job, Media Generation Usage, Media Approval, Media Processing Job (Canva Design in ADR-008).
3. Forbidden for persistent media: Frappe `File`, permanent local directories, Reckon-owned S3 or other object
   storage. Temporary files follow ADR-009.
4. OAuth: refresh tokens in encrypted Password fields, never sent to the browser, never logged; minimum scope
   (evaluate `drive.file` first, broader only with written justification); handle expiry, revocation and
   reconnect; a connection is always re-verified before use.
5. Upload is idempotent (idempotency key per asset revision), verified by reading back from Drive and comparing
   checksum, and only then is metadata committed and the temporary file deleted. The app never makes files public
   or changes the customer's sharing.
6. An automated storage-invariant test fails CI if media code writes to `File`, local permanent paths or other
   storage.
7. The existing social post image (user-supplied, public so Meta can fetch it) is a separate matter: it is
   user-uploaded publishing material, not generated media. It stays on `File` until the owner decides otherwise
   (open question).

## Alternatives

- Reckon-owned object storage with export to Drive. Rejected: makes Reckon a permanent store, contrary to the
  owner's rule and privacy posture.
- Frappe `File` with external storage plugin. Rejected for the same reason.
- Reference-only (customers paste URLs). Rejected: no verification, poor UX.

## Consequences

- Positive: customers own and control their media; no storage cost or retention liability for Reckon.
- Negative: Drive API quotas, outages and revoked access become product failure modes; every media feature needs
  a Drive connection; `drive.file` may limit access to existing customer files.
- Security: token handling, scope minimisation, tenant-specific connections (the Company on the connection must
  equal the Company of the job), no public sharing.
- Migration: none for existing data. Phase 2 adds DocTypes and the Drive service.
