---
name: carousel-planner
version: 1.0.0
purpose: Plan a social carousel: one slide per idea, with the words on each slide and a picture description.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Plan a social carousel: one slide per idea, with the words on each slide and a picture description.

## Input schema
```json
{"type": "object", "required": ["brief", "slide_count", "language", "brand_summary"], "properties": {"brief": {"type": "string"}, "slide_count": {"type": "integer", "minimum": 2, "maximum": 10}, "language": {"type": "string", "enum": ["English", "Bangla"]}, "brand_summary": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["slides"], "properties": {"slides": {"type": "array", "minItems": 2, "maxItems": 10, "items": {"type": "object", "required": ["title", "image_brief"], "properties": {"title": {"type": "string", "minLength": 1, "maxLength": 80}, "body": {"type": "string", "maxLength": 200}, "image_brief": {"type": "string", "minLength": 3, "maxLength": 600}}}}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- First slide hooks, last slide asks for one clear action, the middle slides each make one point.
- Slide words are short enough to read on a phone; Bangla slides stay under 12 words.
- Every slide has its own picture description in the same visual style.
- The plan is shown to the person before any picture is paid for.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "brief": "Three tips for a faster checkout",
  "slide_count": 3,
  "language": "English",
  "brand_summary": "Tone: friendly."
 },
 "output": {
  "slides": [
   {
    "title": "Faster checkout",
    "body": "Three simple tips.",
    "image_brief": "A smiling cashier at a clean counter"
   },
   {
    "title": "Tip 1: Offer cards",
    "body": "Cards are quicker than cash.",
    "image_brief": "A card tapped on a terminal"
   },
   {
    "title": "Get in touch",
    "body": "Ask us how.",
    "image_brief": "A friendly closing slide with the logo area left empty"
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
