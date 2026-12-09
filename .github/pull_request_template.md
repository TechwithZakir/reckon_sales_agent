<!-- Optional: this repo is pushed straight to main. Use this template if a PR is ever opened (blueprint 12.2 / Appendix A). -->

## Objective
What problem does this PR solve?

## Related Issue
RSA-XXX

## Scope
What is included?

## Non-goals
What is intentionally excluded?

## Architecture Impact
- [ ] No architecture impact
- [ ] API changes
- [ ] DocType changes
- [ ] LangGraph changes
- [ ] Provider integration
- [ ] Storage changes
- [ ] Security changes

## Files Changed
List the files, and any lead-owned file touched (`hooks.py`, shared DocType JSON, `pyproject.toml`, `patches.txt`).

## Migration
Patches, schema changes or backfills, or "none".

## Testing
- [ ] Unit tests
- [ ] Integration tests
- [ ] Tenant isolation tests
- [ ] Permission tests
- [ ] Migration tests
- [ ] Manual QA

## Tenant Isolation
How is Company scoping enforced and tested for what this changes?

## Security and Privacy
Explain tenant, credential, data and permission implications.

## Provider and Credential Requirements
New providers, keys, scopes or settings needed (names only, never values).

## Storage
Confirm compliance with Google Drive-only persistent media storage.

## Licence
List any new third-party dependencies or copied source, and the `THIRD_PARTY_SOURCE_REGISTER.md` entry.

## Deployment
Describe deployment and migration requirements.

## Rollback
Describe rollback or forward-fix steps.

## Evidence
Add logs, screenshots or test results where applicable.

## Risk level
- [ ] Low
- [ ] Medium
- [ ] High (OAuth, permissions, billing, tenant isolation, migrations, sending or publishing): needs owner sign-off
- [ ] Critical (production secrets, destructive operations, deployment): needs explicit human approval
