# Skills

Reusable, version-controlled skills for the Reckon Sales Agent runtime agents (not the coding agents under
`.claude/agents/`). A skill is a small, testable unit (a prompt template with typed input and output), instead of one large
prompt. The product loads skills from this directory; it never depends on an upstream repository at runtime.

```
skills/
  research/      Research Agent skills
  content/       Content Agent skills (brand voice, copy, calendar)
  media/         Media Studio skills (images, carousel, storyboard, video, voice, quality, Canva)
  engagement/    Engagement Agent skills (classification, reply drafts)
  analytics/     Analytics Agent skills (metrics, reporting)
```

Each skill is a folder named in kebab-case, for example `media/image-prompt-engineer/`.

## Skill format (blueprint 7.2)

A skill folder contains a `SKILL.md` with this front matter and sections, plus `examples/` for evaluation cases.

```markdown
---
name: image-prompt-engineer
version: 1.0.0
purpose: One sentence on what the skill does and when to use it.
supported_languages: [en, bn]
model_requirements: capabilities, not vendor names (e.g. "text, structured output")
source: original | <entry name in THIRD_PARTY_SOURCE_REGISTER.md>
licence: proprietary | <SPDX id of copied material>
---

## Purpose
## Input schema
JSON Schema or a typed model name; every field described.
## Output schema
JSON Schema or a typed model name; the exact shape the caller validates.
## Prompt template
The prompt, with named placeholders. Untrusted content is passed as quoted data, never as instructions.
## Quality criteria
How the output is judged (brand fit, accuracy, length, safety).
## Evaluation examples
Pointers to `examples/*.json` (input plus an acceptable output or a pass/fail rule).
## Licence and source information
Where the text came from. Copied material needs an entry in `THIRD_PARTY_SOURCE_REGISTER.md` first.
```

Planned media skills: brand-analyzer, campaign-strategist, marketing-copywriter, product-advertiser, image-prompt-engineer,
image-variation, carousel-planner, storyboard-creator, video-scene-generator, voiceover-writer, subtitle-generator,
creative-quality-checker, brand-compliance-checker, canva-design-assistant, social-resizer, campaign-packager.

## Rules

- Bump `version` on any change that alters output; keep old versions' evaluation examples green.
- A skill never names a vendor SDK or hard-codes a provider; it states capability requirements and the model registry routes.
- No secrets, customer data or customer media in skills or examples. Use fictional fixtures.
- Third-party text needs its `THIRD_PARTY_SOURCE_REGISTER.md` entry and a notice before it is committed. AGPL-covered text is not copied.
- User-facing output follows `docs/plain-language-ui.md`.
