# Open-source skill reuse: source register (blueprint section 10)

Reviewed 2026-12-13 by the S4 stream (Claude). Method: the GitHub API and raw files of each repository at the commit
named below (public data only); LICENSE text read, manifests and READMEs read, 40 randomly chosen source files per
repository checked for their own headers, dependency manifests read. **Nothing from any repository below has been
copied into this repository.** Every skill under `skills/` is original (`source: original`). The product never depends on an
upstream repository at runtime.

Summary for the lead (full records follow):

| Candidate | Licence that governs | Decision | Why |
| --- | --- | --- | --- |
| SocialForge | **AGPL-3.0** (LICENSE file), while its README, `package.json` and plugin manifests say MIT | **Reject for copying; reference only** | The two statements conflict. The LICENSE file is the legal text, so treat everything as AGPL. AGPL text or code is not copied into a proprietary SaaS without a legal decision. |
| Canva Skills | Apache-2.0 | **Reuse allowed in principle; not used yet. Reference only for now** | Licence is clear and compatible. The skills depend on Canva's own MCP tools and describe Canva's product, so they do not fit our Drive-first flow (ADR-008). Reuse needs attribution and a change notice (see below). |
| 37Studio | MIT | **Reference only** | MIT is permissive, but it is a Go and React application, not reusable skill text, and it bundles tools with their own licences. Patterns are read, not copied. |
| TryPost, OpenPost | AGPL (per blueprint 10.1; not inspected) | **Reject for copying; reference only** | Not opened at all in this review, so nothing can have been copied. |
| n8n examples | not reviewed | Reference only | Our workflow is an original Python implementation. |

**Needs a legal decision (the owner or counsel decides; the build does not wait on any of these):**

1. SocialForge: which licence applies, given the conflict between the LICENSE file (AGPL-3.0) and the MIT claims in the
   README, `package.json`, five plugin manifests and `CONTRIBUTING.md`? Only the author can resolve it (ask them to correct the
   repository or give written permission). Until then: no copying, and no near-copying of its prompt text either.
2. Canva Skills: is reuse of Apache-2.0 skill text acceptable together with Canva's Developer Terms and brand rules (the
   skills describe a Canva MCP server we do not use)? Only needed if we ever decide to adapt one of the 15 skills.
3. Whether tenants may be sent to Canva at all (gate item 6.1 in `docs/architecture/canva-gate.md`): unrelated to licences, same owner.

---

## SocialForge

- Repository URL: https://github.com/indranilbanerjee/socialforge
- Commit SHA: `4053fc27dd66108c37e101e948f4a446422c4ccb` (2026-12-02, default branch `main`; package version 1.33.0)
- Licence (SPDX id and path): **AGPL-3.0**, `LICENSE` (GNU Affero General Public License version 3, 34,523 bytes, standard FSF text).
  GitHub's licence detector also reports AGPL-3.0.
- Conflicting statements: `README.md` (badge "license-MIT" and "The plugin is free (MIT-licensed)"), `package.json`
  (`"license": "MIT"`), `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`,
  `.github/plugin/plugin.json`, `.grok-plugin/plugin.json` (all `"license": "MIT"`), and `CONTRIBUTING.md` (contributions are
  licensed under MIT). A plugin manifest even links its terms to the same `LICENSE` file.
- Per-file headers: 40 sampled files (`.py`, `.js`, `.md`) have no copyright, SPDX or licence header, so no file-level
  licence overrides the repository one. 297 files in total (155 `.md`, 96 `.py`); 23 skills under `skills/`.
- Dependency review: `package.json` lists no installable runtime dependencies that matter here; no `requirements.txt` or
  `pyproject.toml` exists, so the 96 Python files import whatever is installed. Not reviewable beyond that.
- Copied paths: none.
- Modifications: n/a (nothing copied).
- Attribution requirements: none while nothing is copied. If it were AGPL, any copied text would force offering the source of our
  combined work to users of the service, which is incompatible with the proprietary product.
- Reviewed by / legal review: technical review only (S4). **Legal decision needed** before any reuse (item 1 above).
- Review date: 2026-12-13
- Status: **rejected for copying** (reference only; ideas such as "adapt copy to platform limits" are generic and already
  exist in our original `agents/social.py`).

## Canva Skills

- Repository URL: https://github.com/canva-sdks/canva-skills
- Commit SHA: `17da9055c440c804b2926a99e9dc4c2eb060fb72` (2026-12-10, default branch `main`; the repository changes often:
  the README says every push to `main` replaces the Latest release)
- Licence (SPDX id and path): **Apache-2.0**, `LICENSE` (11,357 bytes, standard text). README agrees.
- Per-file headers: 40 sampled files; 5 `SKILL.md` files carry front matter `license: Apache-2.0` (consistent). No `NOTICE`
  file exists, so no NOTICE text has to be carried. 134 files, 54 `SKILL.md` across several plugin folders (the same 15
  skills repeated per host: `canva-agent-guide`, `canva-autofill`, `canva-brand-check`, `canva-bulk-create`, `canva-cli`,
  `canva-create-flyer`, `canva-design-feedback`, `canva-edit-design`, `canva-implement-feedback`, `canva-instagram-post`,
  `canva-product-ad`, `canva-resize-for-social-media`, `canva-social-media-campaign`, `canva-template-autofill-setup`,
  `canva-thumbnail-maker`).
- Dependency review: `package.json` has only dev dependencies (`@anthropic-ai/sdk`, `@types/node`, `typescript`), not shipped
  with the skills; nothing to carry.
- Fit: the skills appear to drive **Canva's own MCP server** (tool names such as create-design; not verified tool by tool) (create-design, editing transactions, commit after approval). Our design uses
  the Connect REST API with explicit export to Drive (ADR-008, `contracts.md` section 14). Skill text that tells an agent to call
  Canva MCP tools would be wrong for us. The ideas worth keeping (confirm the product in the ad matches the source photo,
  check price and offer against the source before export) are generic quality checks we write ourselves in
  `skills/media/creative-quality-checker/`.
- Copied paths: none.
- Obligations if a skill is ever adapted (Apache-2.0 section 4): ship the licence text, keep copyright and attribution notices,
  mark changed files as changed, and add the entry to `THIRD_PARTY_NOTICES.md`. Canva trademarks and brand rules still apply.
- Reviewed by / legal review: technical review only. Legal review is recommended only if reuse is decided (item 2).
- Review date: 2026-12-13
- Status: **proposed, not used** (reference only).

## 37Studio

- Repository URL: https://github.com/Shaitrish/37studio
- Commit SHA: `d86c428208aab717ef9c2dab8d749edf4da1e2be` (2026-11-22, default branch `main`)
- Licence (SPDX id and path): **MIT**, `LICENSE` (1,066 bytes, "Copyright (c) 2026 Shaitrish"). README and CONTRIBUTING agree.
  README adds: the open-source tools 37Studio bundles (HyperFrames, ffmpeg, faster-whisper and others) keep their own licences.
- Per-file headers: 40 sampled files (Go, TSX, Markdown) have no header. 277 files: 103 Go, 36 WebP, 25 TSX, 24 SVG; only one
  skill file (`skills/37studio/SKILL.md`).
- Dependency review: Go: `github.com/google/uuid` (BSD-3-Clause), `golang.org/x/sys` (BSD-3-Clause), `modernc.org/sqlite`
  and its helpers (BSD-3-Clause; to be confirmed by an automated licence scan if ever shipped). Web: React (MIT),
  `@phosphor-icons/react` (MIT), Vite (MIT), TypeScript (Apache-2.0), `@hyperframes/player` (licence not checked: **unknown**).
  ffmpeg is LGPL or GPL depending on the build: we already run our own FFmpeg in an isolated process
  (`media/video/`), so nothing here changes that.
- Fit: a Go and React application. Not reusable inside a Frappe app. Only design patterns are of interest (job queue with
  checkpoints, platform caption limits), and those we already implement originally. Its brand folder, images and icons are not
  to be copied (not covered by the clear grant of the MIT text for brand use).
- Copied paths: none.
- Obligations if any code were copied (MIT): keep the copyright line and licence text in `THIRD_PARTY_NOTICES.md`.
- Reviewed by / legal review: technical review only; none needed while nothing is copied.
- Review date: 2026-12-13
- Status: **reference only**.

## TryPost and OpenPost (not inspected)

- Blueprint 10.1 lists them as AGPL publishing references. They were **not opened** in this review. The publishing service
  (`media/publishing/`) was written from the official Facebook Graph and LinkedIn Posts API documentation through the existing
  `agents/social.py` clients, with no reference to their code. No dependency on either.
- Status: **rejected for copying**. Any future look is read-only; copying needs an explicit legal decision recorded here.

---

## Maintenance rules

- Re-run this review (new SHA, licence, headers) before any copy; the SHA above is the only state that was reviewed.
- A copied file gets: entry here, notice in `THIRD_PARTY_NOTICES.md`, `source:` and `licence:` in the skill front matter.
- `THIRD_PARTY_SOURCE_REGISTER.md` keeps the template and the list of copied sources (still empty); this file is the
  review record of the candidates.
