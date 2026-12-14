---
name: reply-suggester
version: 1.0.0
purpose: Suggest two short draft replies to a customer comment, in the comment's language. Draft only; nothing is posted.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Suggest two short draft replies to a customer comment, in the comment's language. Draft only; nothing is posted.

## Input schema
```json
{"type": "object", "required": ["comment", "language"], "properties": {"comment": {"type": "string"}, "language": {"type": "string"}, "post_caption": {"type": "string"}, "brand_summary": {"type": "string"}, "approved_facts": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["replies"], "properties": {"replies": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 600}, "tone": {"type": "string", "maxLength": 40}}}}}}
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
  "comment": "Do you deliver?",
  "language": "English"
 },
 "output": {
  "replies": [
   {
    "text": "Thanks for asking! We will message you the details.",
    "tone": "warm"
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
