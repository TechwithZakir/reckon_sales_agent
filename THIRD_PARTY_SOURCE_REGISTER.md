# Third-party source register

Every piece of third-party source, prompt, skill text or asset copied into this repository is recorded here **before** it is
committed (blueprint section 10.2). The register is currently **empty: nothing has been copied**.

Candidate repositories (research candidates, not approved dependencies):

| Candidate | Intended use | Review requirement |
| --- | --- | --- |
| SocialForge | Marketing skills, prompts, workflow patterns | Verify the exact licence and every copied file; do not assume MIT |
| Canva Skills | Canva integration and design skills | Verify Apache-2.0 obligations |
| 37Studio | Agent and workflow implementation patterns | Verify MIT licence and dependencies |
| TryPost | Social publishing reference | AGPL: no code copied without an explicit legal decision |
| OpenPost | Publishing workflow reference | AGPL: no code copied without an explicit legal decision |
| n8n examples | Workflow design references | Prefer an original Python implementation |

## Before copying anything

1. Inspect the exact `LICENSE` file.
2. Record the upstream commit SHA.
3. Inspect each file's own header.
4. Review dependency licences.
5. List modified files.
6. Preserve the required attribution (add it to `THIRD_PARTY_NOTICES.md`).
7. Get legal review where required. AGPL-covered code is never copied into this proprietary app without an explicit legal decision recorded here.

The product must not depend on an upstream repository being available or unchanged at runtime.

## Entry template

Copy this block for each source and fill every field. Use "n/a" only with a reason.

```
### <short name>

- Repository URL:
- Commit SHA:
- Licence (SPDX id and path of the LICENSE file):
- Copied paths (upstream path -> path here):
- Modifications (what changed, and in which files):
- Attribution requirements:
- Dependency review (licences of what it pulls in):
- Reviewed by / legal review (if required):
- Review date:
- Status: proposed | approved | rejected | removed
```

## Entries

| Source | Used for | Notes |
| --- | --- | --- |
| Chatwoot (MIT core only) | Logic and widget/portal behaviour for Conversations | Per-file register in docs/conversation-agent/SOURCES.md; `enterprise/` is never used; SLA, capacity, the AI assistant and semantic search are clean-room |

No Chatwoot file is copied yet (Step 0 of Conversations only registers the notice). The licence review of the candidates (SocialForge is AGPL-3.0 despite MIT claims in its README;
Canva Skills Apache-2.0; 37Studio MIT; all reference only) is in `skills/SOURCES.md`, reviewed 2026-12-13.
