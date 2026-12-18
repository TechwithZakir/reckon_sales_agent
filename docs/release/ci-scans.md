# CI security scans (release gate B6)

Every push and pull request runs four scans. Together they cover secrets, vulnerable dependencies and licences.
A weekly scheduled run (`security-scans.yml`) catches advisories published after the last commit.

| Scan | Job (file) | Tool, pinned | Fails when |
| --- | --- | --- | --- |
| Secrets in tracked files | `secrets` (ci.yml) | `scripts/secret_scan.py` (stdlib) | a file holds something shaped like a live credential |
| Secrets in git history | `history-secrets` (security-scans.yml) | gitleaks 8.30.1, checksum verified | any commit, old or new, holds a credential |
| Python vulnerabilities | `dependencies` (ci.yml) | pip-audit 2.10.1 | a declared dependency or its dependency has a known advisory |
| Python licences | `dependencies` (ci.yml) | pip-licenses 6.0.2 + `scripts/license_check.py` | a package licence is not in `.github/license-allowlist.json` (GPL/AGPL/LGPL/SSPL are named COPYLEFT) |
| JavaScript vulnerabilities | `js-dependencies` (security-scans.yml) | npm audit | a runtime dependency has any advisory (extension has none; e2e dev tooling: see below) |

The `dependencies` job also prints a table of the direct dependency licences (`scripts/licence_report.py`) in the run
summary and uploads a CycloneDX software bill of materials (`sbom` artifact, 90 days).

Run them by hand (the unit venv plus `pip install pip-audit pip-licenses`):

```
python scripts/secret_scan.py
python -m pip_audit --strict --desc
pip-licenses --format=json | python scripts/license_check.py
python scripts/licence_report.py
```

## Reading a failure

Output never contains a secret value; it names the file and line only.

- **`secrets`**: `path:LINE: looks like <shape> (value hidden)`. Open that line.
- **`history-secrets`**: gitleaks prints `File`, `Line`, `Commit` and a redacted `Secret`. The credential is in the git
  history even if the current file is clean.
- **`dependencies`**: pip-audit lists the package, the installed version, the advisory id and the fixed version.
  The licence step prints `not allowed: <package>: <licence>`; `COPYLEFT` means GPL/AGPL family.
- **`js-dependencies`**: npm audit names the package, severity and advisory link.

## What to do about a real finding

1. **A real secret is never fixed by allowlisting.** Revoke or rotate it at the provider first, then remove it from the
   code. For a secret in git history, rotation is the fix (history is not rewritten: the owner's rule is no force-push).
   Only after rotation may the old commit be allowlisted by fingerprint (below).
2. **A vulnerable package**: raise the minimum in `pyproject.toml` (lead-owned) or the pin in `e2e/package.json`.
3. **A copyleft licence**: do not ship it in the SaaS. Replace the package, or the owner decides and records an exception.

## Adding an allowlist entry (known test fixtures only, each with a reason)

- Tracked-file scan: add a path glob line to `.github/secret-scan-allowlist.txt`.
- History scan: add a path to `[allowlist] paths` or a regex to `regexes` in `.gitleaks.toml`, or, for one
  already-rotated commit, its fingerprint (the `Fingerprint` line of the report: `commit:path:rule:line`) on its own line in
  a `.gitleaksignore` file at the repository root.
- Licence: add the package and the reason to `exceptions` in `.github/license-allowlist.json`, or a new SPDX-style
  substring to `allowed` (owner decision for anything copyleft).

## Known limits and open findings

- gitleaks is downloaded in CI and verified against the checksum file published in the same release. Pinning the
  archive's own sha256 in the workflow would also protect against a tampered release; add it when convenient.
- The e2e dev tooling `@playwright/test` 1.48.2 has high advisories (certificate verification when downloading
  browsers, fixed in 1.55.1). It is dev-only, so the dev audit step warns instead of failing. Bump the pin in
  `e2e/package.json` (and re-run the e2e suite), then delete `continue-on-error` from that step.
- `e2e/` and `extension/` have no lockfile; CI generates one on the fly (`--package-lock-only`) to audit. Committing
  lockfiles would make the audit reproducible.
