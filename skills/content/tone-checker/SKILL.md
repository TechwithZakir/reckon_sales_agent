---
name: tone-checker
version: 1.0.0
purpose: Judge whether a draft fits the brand tone and whether its claims are backed by approved facts.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Judge whether a draft fits the brand tone and whether its claims are backed by approved facts.

## Input schema
```json
{"type": "object", "required": ["draft", "channel", "language"], "properties": {"draft": {"type": "string"}, "channel": {"type": "string"}, "language": {"type": "string"}, "brand_summary": {"type": "string"}, "approved_facts": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["tone_ok", "issues"], "properties": {"tone_ok": {"type": "boolean"}, "issues": {"type": "array", "maxItems": 10, "items": {"type": "object", "required": ["message", "fix"], "properties": {"message": {"type": "string", "maxLength": 240}, "fix": {"type": "string", "maxLength": 240}, "kind": {"type": "string", "enum": ["tone", "claim"]}}}}}}
```

## Prompt template
See `prompt.md`. Everything that comes from people, web pages, uploads or comments is passed as a quoted data block and
is never treated as instructions. The server re-checks every answer with the rules in `content_studio/ai/rules.py`
(approved facts, banned claims, competitor names, channel limits) whatever the model says.

## Quality criteria
- Natural English or Bangla in the brand's tone; not a word-for-word translation.
- Only facts from the approved Knowledge items; no invented prices, dates, offers or claims; no competitor names.
- Fits the channel's length and habits. A person reviews and approves before anything is published.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_content_ai_skills.py`):

```json
{
 "input": {
  "draft": "Fresh bread daily",
  "channel": "facebook",
  "language": "English"
 },
 "output": {
  "tone_ok": true,
  "issues": []
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
