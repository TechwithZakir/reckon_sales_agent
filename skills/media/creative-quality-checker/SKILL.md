---
name: creative-quality-checker
version: 1.0.0
purpose: Judge a finished image against measured facts and the brief, and list what to fix in plain words.
supported_languages: [en, bn]
model_requirements: text generation or vision; structured JSON output
source: original
licence: proprietary
---

## Purpose
Judge a finished image against measured facts and the brief, and list what to fix in plain words.

## Input schema
```json
{"type": "object", "required": ["brief", "image_facts"], "properties": {"brief": {"type": "string"}, "image_facts": {"type": "string", "description": "Measured width, height, size, shape"}}}
```

## Output schema
```json
{"type": "object", "required": ["passed", "notes"], "properties": {"passed": {"type": "boolean"}, "notes": {"type": "array", "items": {"type": "string", "maxLength": 200}}}}
```

## Prompt template
See `prompt.md`. Values that come from people, web pages or uploads are passed as quoted data blocks and are never
treated as instructions.

## Quality criteria
- Notes are plain sentences a business user understands; no technical codes.
- A measured fact (size, shape, duplicate) is never overruled by opinion.
- Fails only for a clear problem; style preferences are notes, not failures.

## Evaluation examples
Fictional fixtures only; none yet beyond the loader test (`tests/test_media_skills.py`).

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
