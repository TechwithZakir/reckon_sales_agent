---
name: hashtag-suggester
version: 1.0.0
purpose: Suggest hashtags for one channel and language from the post topic and the brand set.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Suggest hashtags for one channel and language from the post topic and the brand set.

## Input schema
```json
{"type": "object", "required": ["channel", "language", "topic"], "properties": {"channel": {"type": "string"}, "language": {"type": "string"}, "topic": {"type": "string"}, "max_tags": {"type": "integer"}, "brand_tags": {"type": "string"}, "best_past_tags": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["hashtags"], "properties": {"hashtags": {"type": "array", "maxItems": 15, "items": {"type": "string", "maxLength": 60}}}}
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
  "channel": "instagram",
  "language": "English",
  "topic": "Fresh bread",
  "max_tags": 5
 },
 "output": {
  "hashtags": [
   "freshbread",
   "bakery",
   "dhakafood"
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
