---
name: idea-generator
version: 1.0.0
purpose: Suggest post ideas that fit the business, the brand, the season and the approved facts.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Suggest post ideas that fit the business, the brand, the season and the approved facts.

## Input schema
```json
{"type": "object", "required": ["brief", "language", "count"], "properties": {"brief": {"type": "string"}, "language": {"type": "string"}, "count": {"type": "integer"}, "company_summary": {"type": "string"}, "brand_summary": {"type": "string"}, "approved_facts": {"type": "string"}, "campaigns": {"type": "string"}, "upcoming_dates": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["ideas"], "properties": {"ideas": {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "object", "required": ["title", "angle", "why_now", "suggested_channels", "suggested_format", "effort"], "properties": {"title": {"type": "string", "maxLength": 120}, "angle": {"type": "string", "maxLength": 400}, "why_now": {"type": "string", "maxLength": 300}, "theme": {"type": "string", "maxLength": 60}, "suggested_channels": {"type": "array", "minItems": 1, "maxItems": 9, "items": {"type": "string"}}, "suggested_format": {"type": "string"}, "effort": {"type": "string", "enum": ["low", "medium", "high"]}}}}}}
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
  "brief": "Winter sale week",
  "language": "English",
  "count": 2
 },
 "output": {
  "ideas": [
   {
    "title": "Winter warm-up tips",
    "angle": "Three ways customers stay warm, with our blankets",
    "why_now": "Cold weeks start soon",
    "suggested_channels": [
     "facebook",
     "instagram"
    ],
    "suggested_format": "carousel",
    "effort": "medium"
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
