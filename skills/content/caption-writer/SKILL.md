---
name: caption-writer
version: 1.0.0
purpose: Write one post for one channel, in English or Bangla, in the brand's tone, using only approved facts.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Write one post for one channel, in English or Bangla, in the brand's tone, using only approved facts.

## Input schema
```json
{"type": "object", "required": ["channel", "language", "topic"], "properties": {"channel": {"type": "string"}, "language": {"type": "string"}, "topic": {"type": "string"}, "limits": {"type": "string"}, "brand_summary": {"type": "string"}, "approved_facts": {"type": "string"}, "banned_claims": {"type": "string"}, "hashtag_sets": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["caption"], "properties": {"caption": {"type": "string", "minLength": 1, "maxLength": 20000}, "hashtags": {"type": "array", "maxItems": 15, "items": {"type": "string", "maxLength": 60}}, "title": {"type": "string", "maxLength": 150}, "summary": {"type": "string", "maxLength": 400}}}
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
  "channel": "facebook",
  "language": "English",
  "topic": "Fresh bread every morning"
 },
 "output": {
  "caption": "Fresh bread, baked at dawn. Come by before work.",
  "hashtags": [
   "freshbread",
   "dhaka"
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
