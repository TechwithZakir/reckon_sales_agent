---
name: social-resizer
version: 1.0.0
purpose: Plan how to fit one finished image to other social shapes by cropping safely or adding background.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Plan how to fit one finished image to other social shapes by cropping safely or adding background.

## Input schema
```json
{"type": "object", "required": ["source_dimensions", "targets"], "properties": {"source_dimensions": {"type": "string"}, "targets": {"type": "array", "items": {"type": "string"}}}}
```

## Output schema
```json
{"type": "object", "required": ["plans"], "properties": {"plans": {"type": "array", "maxItems": 5, "items": {"type": "object", "required": ["target", "method"], "properties": {"target": {"type": "string"}, "method": {"type": "string", "enum": ["crop_centre", "crop_top", "pad_background", "regenerate"]}, "note": {"type": "string", "maxLength": 200}}}}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- Never crops more than 30% of the picture; picks regenerate instead.
- One plan per requested target, using only the allowed methods.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "source_dimensions": "1024x1024",
  "targets": [
   "9:16",
   "16:9"
  ]
 },
 "output": {
  "plans": [
   {
    "target": "9:16",
    "method": "pad_background",
    "note": "Square to story would crop 44%, so add background."
   },
   {
    "target": "16:9",
    "method": "pad_background",
    "note": "Keep the whole picture."
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
