---
name: content-repurposer
version: 1.0.0
purpose: Turn one article, page or text into posts for the chosen channels.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output
source: original
licence: proprietary
---

## Purpose
Turn one article, page or text into posts for the chosen channels.

## Input schema
```json
{"type": "object", "required": ["source_text", "channels", "language"], "properties": {"source_text": {"type": "string"}, "channels": {"type": "string"}, "language": {"type": "string"}, "brand_summary": {"type": "string"}, "approved_facts": {"type": "string"}, "banned_claims": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["posts"], "properties": {"posts": {"type": "array", "minItems": 1, "maxItems": 9, "items": {"type": "object", "required": ["channel", "caption"], "properties": {"channel": {"type": "string"}, "caption": {"type": "string", "maxLength": 20000}, "hashtags": {"type": "array", "maxItems": 15, "items": {"type": "string", "maxLength": 60}}, "title": {"type": "string", "maxLength": 150}, "summary": {"type": "string", "maxLength": 400}}}}}}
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
  "source_text": "We opened a second shop in Uttara.",
  "channels": "facebook, x",
  "language": "English"
 },
 "output": {
  "posts": [
   {
    "channel": "facebook",
    "caption": "We opened a second shop in Uttara. Come and say hello."
   },
   {
    "channel": "x",
    "caption": "Our second shop is open in Uttara."
   }
  ]
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. No third-party text is included.
