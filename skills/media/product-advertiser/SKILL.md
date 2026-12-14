---
name: product-advertiser
version: 1.0.0
purpose: Turn a product description into a product advertisement brief (headline, picture brief, call to action) that keeps the product exactly as supplied.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Turn a product description into a product advertisement brief (headline, picture brief, call to action) that keeps the product exactly as supplied.

## Input schema
```json
{"type": "object", "required": ["product", "benefits", "language"], "properties": {"product": {"type": "string"}, "benefits": {"type": "string"}, "audience": {"type": "string"}, "language": {"type": "string"}, "brand_summary": {"type": "string"}, "reference_count": {"type": "integer"}}}
```

## Output schema
```json
{"type": "object", "required": ["headline", "image_brief", "call_to_action"], "properties": {"headline": {"type": "string", "maxLength": 80}, "image_brief": {"type": "string", "maxLength": 600}, "call_to_action": {"type": "string", "maxLength": 60}, "claims_to_check": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 120}}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- The picture brief describes the product as given and never invents packaging, logos or certifications.
- Claims about results, prices or health are listed in `claims_to_check` for a person to confirm.
- Short headline; one clear call to action; words are in the requested language.
- Output always goes to human review: product identity cannot be verified by a machine.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "product": "Handmade soap bar",
  "benefits": "Gentle, natural oils",
  "audience": "Families",
  "language": "English",
  "brand_summary": "Tone: calm",
  "reference_count": 1
 },
 "output": {
  "headline": "Gentle on every day",
  "image_brief": "The soap bar exactly as in the reference photo on a bathroom shelf with soft light",
  "call_to_action": "Order today",
  "claims_to_check": [
   "Natural oils"
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
