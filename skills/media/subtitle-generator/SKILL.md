---
name: subtitle-generator
version: 1.0.0
purpose: Turn timed speech segments into short, readable subtitle lines that keep their timing.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Turn timed speech segments into short, readable subtitle lines that keep their timing. The timing itself always comes from
the transcription or the storyboard, never from the model.

## Input schema
```json
{"type": "object", "required": ["segments", "language"], "properties": {"segments": {"type": "string"}, "language": {"type": "string", "enum": ["English", "Bangla"]}, "max_line_chars": {"type": "integer"}}}
```

## Output schema
```json
{"type": "object", "required": ["lines"], "properties": {"lines": {"type": "array", "minItems": 1, "maxItems": 200, "items": {"type": "object", "required": ["start", "end", "text"], "properties": {"start": {"type": "number", "minimum": 0}, "end": {"type": "number", "minimum": 0}, "text": {"type": "string", "minLength": 1, "maxLength": 200}}}}}}
```

## Prompt template
See `prompt.md`. The segments are quoted data.

## Quality criteria
- Every output line lies inside the time span of an input segment; lines never overlap and run forward.
- At most two short lines of text per subtitle; wording matches what is said.
- Fixes spelling and punctuation only; never adds or removes meaning.
- The result is checked by `subtitles.validate_segments` before use; a failure falls back to the plain segments.

## Evaluation examples
Fictional fixtures only; none yet beyond the loader test.

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
