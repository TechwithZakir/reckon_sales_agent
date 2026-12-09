# ADR-010: Development governance (push to main, two parallel dev sessions, risk-based review)

- Status: Accepted by the owner's standing rules; details proposed (Phase 0)
- Date: 2026-12-09
- Review date: 2027-03-09

## Context

Blueprint 11 and 12 describe isolated worktrees per coding agent, feature branches, a `develop` integration
branch, protected `main`, required pull requests, CODEOWNERS and auto-merge for low and medium risk. The owner
replaced that model: work is pushed straight to `main`, there is no PR flow and no held branches, and two
developer sessions work in parallel on disjoint files. The repo today has a single branch, CI on every push
(`.github/workflows/ci.yml`: ruff, unit tests, JS syntax, Frappe v16 install, migrate, smoke, tenant audit), no
branch protection, and no PR template.

## Decision

1. **Branching.** Everything lands on `main`. No `develop`, no feature branches, no PRs. This replaces blueprint
   12.1 and 12.4 (protected branches, required PRs, merge queue). The blueprint's "never push to main" rule in
   Appendix B does not apply; `CLAUDE.md` follows this ADR.
2. **Parallel sessions.** At most two developer sessions at once, with file ownership split by workstream (the
   lead assigns it in the contracts document). Shared files are touched by one owner at a time: `hooks.py`,
   shared DocType JSON, `pyproject.toml`, migration patches, `constants.py`, CI workflow. A session commits only
   files it changed and never stashes, resets or switches branches in a shared checkout.
3. **Small commits, CI after every push.** Each push is read for CI results (unit and bench jobs). A red `main`
   is fixed before new work. CI failures are investigated, not dismissed.
4. **Risk-based review replaces PR approval.** Risk is judged per change:
   - Low (docs, isolated tests, UI text): self-check, CI green.
   - Medium (provider adapters, isolated agent workflow): CI green plus a review pass (a second session or the
     `code-review` skill) before or right after push.
   - High (OAuth, permissions, billing, tenant isolation, migrations, sending or publishing): review by a
     reviewer session plus owner sign-off before the push, QA/security checks documented in the commit message.
   - Critical (production secrets, destructive operations, production deploy): explicit owner approval; no agent
     deploys or touches production secrets.
5. **Release.** Production deployment is a human action by the owner using `scripts/deploy.sh` after a backup, a
   sandbox check and smoke tests. Agents never deploy or use production data or credentials.
6. **CI hardening.** Add secret scanning, dependency and licence scans, a formatter check, a package build and
   storage-invariant tests; pin actions to commit SHAs and pin the `reckon_saas_platform` ref. Required because
   without PR gates, CI is the only automatic control.
7. **Records.** `docs/architecture/CHECKLIST.md` is the progress record (lead edits it); ADRs record decisions;
   the third-party source register (Track B) records copied source and licences. Commit messages state
   migration needs and security impact for medium risk and above.

## Alternatives

- Adopt the blueprint's PR and develop model. Rejected by the owner: overhead for a small team.
- Trunk with feature flags only and no review. Rejected: high-risk areas need a second look.
- Required pre-push checks via local hooks. Possible addition; not a substitute for CI.

## Consequences

- Positive: fast flow, no stale branches, one history.
- Negative: a bad push is live on `main` at once; the only gate is CI and discipline; no audit-friendly PR
  trail, so commit messages carry the review record; blueprint checklist items about branch protection and
  auto-merge are not applicable and must be dropped from the release checklist.
- Security: high-risk changes need a human gate that does not rely on tooling; secrets never in commits.
- Migration: update `CLAUDE.md`, the PR template (Track B may keep it as a commit checklist) and the blueprint
  release checklist wording to match.
