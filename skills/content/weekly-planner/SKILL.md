---
name: weekly-planner
version: 1.0.0
purpose: Plan a week of draft posts with a caption for each channel, all as drafts for a person to approve.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Plan a week of draft posts with a caption for each channel, all as drafts for a person to approve.

## Input schema
```json
{"type": "object", "required": ["week_start", "language", "channels", "post_count"], "properties": {"week_start": {"type": "string"}, "language": {"type": "string"}, "channels": {"type": "string"}, "post_count": {"type": "integer"}, "company_summary": {"type": "string"}, "brand_summary": {"type": "string"}, "approved_facts": {"type": "string"}, "campaigns": {"type": "string"}, "upcoming_dates": {"type": "string"}, "best_times": {"type": "string"}, "saved_ideas": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["week"], "properties": {"week": {"type": "array", "minItems": 1, "maxItems": 14, "items": {"type": "object", "required": ["day", "time", "title", "variants"], "properties": {"day": {"type": "integer", "minimum": 0, "maximum": 6}, "time": {"type": "string", "maxLength": 5}, "title": {"type": "string", "maxLength": 120}, "theme": {"type": "string", "maxLength": 60}, "suggested_format": {"type": "string"}, "idea": {"type": "string", "maxLength": 300}, "variants": {"type": "array", "minItems": 1, "maxItems": 9, "items": {"type": "object", "required": ["channel", "caption"], "properties": {"channel": {"type": "string"}, "caption": {"type": "string", "maxLength": 20000}, "hashtags": {"type": "array", "maxItems": 15, "items": {"type": "string", "maxLength": 60}}, "title": {"type": "string", "maxLength": 150}, "summary": {"type": "string", "maxLength": 400}}}}}}}}}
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
  "week_start": "2026-12-21",
  "language": "English",
  "channels": "facebook",
  "post_count": 1
 },
 "output": {
  "week": [
   {
    "day": 1,
    "time": "19:00",
    "title": "Morning bake",
    "theme": "behind the scenes",
    "suggested_format": "image",
    "variants": [
     {
      "channel": "facebook",
      "caption": "Fresh bread at dawn."
     }
    ]
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
