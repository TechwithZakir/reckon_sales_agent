---
name: campaign-strategist
version: 1.0.0
purpose: Turn a business goal into a short campaign angle with the pictures and posts it needs, ready for a person to approve.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Turn a business goal into a short campaign angle with the pictures and posts it needs, ready for a person to approve.

## Input schema
```json
{"type": "object", "required": ["goal", "audience", "language"], "properties": {"goal": {"type": "string"}, "audience": {"type": "string"}, "language": {"type": "string"}, "brand_summary": {"type": "string"}, "channels": {"type": "array", "items": {"type": "string"}}}}
```

## Output schema
```json
{"type": "object", "required": ["angle", "assets"], "properties": {"angle": {"type": "string", "maxLength": 200}, "assets": {"type": "array", "minItems": 1, "maxItems": 8, "items": {"type": "object", "required": ["kind", "brief"], "properties": {"kind": {"type": "string", "enum": ["image", "carousel", "video"]}, "brief": {"type": "string", "maxLength": 400}, "channel": {"type": "string"}}}}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- One clear angle; every asset brief serves the stated goal and audience.
- Never invents offers, prices, dates or claims the input does not contain.
- Nothing is created or published by this skill: a person approves each brief first.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "goal": "Sell out the spring menu",
  "audience": "Local families",
  "language": "English"
 },
 "output": {
  "angle": "Spring flavours, made fresh for the family table.",
  "assets": [
   {
    "kind": "image",
    "brief": "Family table with spring dishes",
    "channel": "instagram"
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
