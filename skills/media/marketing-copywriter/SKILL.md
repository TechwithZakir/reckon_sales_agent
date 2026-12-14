---
name: marketing-copywriter
version: 1.0.0
purpose: Write short marketing copy (headline, caption, call to action) for a finished picture, in the brand's tone and language.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Write short marketing copy (headline, caption, call to action) for a finished picture, in the brand's tone and language.

## Input schema
```json
{"type": "object", "required": ["picture_summary", "language", "channel"], "properties": {"picture_summary": {"type": "string"}, "language": {"type": "string"}, "channel": {"type": "string"}, "brand_summary": {"type": "string"}, "banned_claims": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["headline", "caption", "call_to_action"], "properties": {"headline": {"type": "string", "maxLength": 80}, "caption": {"type": "string", "maxLength": 400}, "call_to_action": {"type": "string", "maxLength": 60}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- Matches the brand tone and the language asked for; no phrase from the banned claims.
- Short, plain, no invented facts; a person reads and approves it before it is used.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "picture_summary": "Fresh bread in a shop window",
  "language": "English",
  "channel": "instagram"
 },
 "output": {
  "headline": "Fresh every morning",
  "caption": "Warm bread, baked at dawn.",
  "call_to_action": "Visit us today"
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
