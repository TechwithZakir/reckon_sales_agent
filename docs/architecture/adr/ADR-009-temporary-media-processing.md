# ADR-009: Temporary media processing

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-03-09 (before Phase 4)

## Context

Generated images and videos must be inspected, transformed (resize, assemble, subtitle) and uploaded, but
persistent storage is only Google Drive (ADR-004). Processing needs scratch space and, for video, FFmpeg. The repo
has no processing code. Risks: leftover files after a crash, path traversal, malicious uploads, FFmpeg abuse,
tenant data mixing in scratch space.

## Decision

1. **Per-job workspace.** Each Media Generation or Processing Job gets its own directory under a configured
   scratch root outside the app and web roots, named by an opaque job ID, created with restrictive permissions.
   No file is addressable from the web. The workspace reference is stored on the job record.
2. **Lifecycle** (blueprint 8.6): Queued, Generating, Temporary output, Quality check, Drive upload, Drive
   verification, Metadata commit, Temporary file cleanup, Completed. Cleanup runs only after Drive confirms the
   file is readable and checksum and metadata are verified. On failure the job state persists, retry is idempotent
   (ADR-004), and a bounded retention (default 24 hours, configurable) applies.
3. **Cleanup and reconciliation.** A scheduled worker removes expired workspaces and reconciles orphans left by
   crashed workers by comparing directories with job records. Failures raise an alert metric.
4. **Isolated execution.** FFmpeg and other native tools run as a subprocess (or container) with a fixed argument
   list (no shell, no string-built commands from untrusted input), timeouts, memory and CPU limits, a read-only
   input mount and write access only to the job workspace, and no network where practical.
5. **Validation before processing.** MIME sniffing (not extension), size limits, dimension, duration and codec
   checks, path-traversal prevention on every filename. Rejected files are cleaned immediately.
6. **No persistence leaks.** Workspaces never hold the only copy of an approved asset; the storage-invariant test
   (ADR-004) also checks that nothing in the scratch root is referenced as a permanent location.
7. Provider-signed URLs and tokens are not written to logs or job error details.

## Alternatives

- Keep outputs in Frappe `File` temporarily. Rejected: `File` is tenant-scoped and backed up, which makes
  "temporary" media persistent in practice and breaks the storage rule.
- Process only in memory. Rejected for video; fine for small images, which may skip the disk.
- Separate processing service. Possible later if load requires; the contract (job record, workspace, Drive upload)
  stays the same.

## Consequences

- Positive: bounded exposure, recoverable jobs, a clear security boundary for FFmpeg.
- Negative: operational work for scratch disk sizing, container or sandbox setup, and cleanup monitoring.
- Security: addresses blueprint 15.4; adds tests for path traversal, oversized files and cleanup after failure.
- Migration: none. The scratch root and retention settings arrive with Phase 2 (images) and Phase 4 (video).
