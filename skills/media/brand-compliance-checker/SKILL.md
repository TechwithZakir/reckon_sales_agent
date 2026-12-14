---
name: brand-compliance-checker
version: 1.0.0
purpose: Check an image and its caption against the company's brand rules and banned claims.
supported_languages: [en, bn]
model_requirements: text generation or vision; structured JSON output
source: original
licence: proprietary
---

## Purpose
Check an image and its caption against the company's brand rules and banned claims.

## Input schema
```json
{"type": "object", "required": ["brand_summary", "image_facts"], "properties": {"brand_summary": {"type": "string"}, "image_facts": {"type": "string"}, "caption": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["compliant", "findings"], "properties": {"compliant": {"type": "boolean"}, "findings": {"type": "array", "items": {"type": "string", "maxLength": 200}}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- Every finding names the rule it relates to in plain words.
- Banned claims found in the caption always make it non-compliant.
- Colour and logo checks come from measured facts, not guesses.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "brand_summary": "Do not show competitors.",
  "image_facts": "1024x1024 png",
  "caption": "Fresh bread daily"
 },
 "output": {
  "compliant": true,
  "findings": []
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
