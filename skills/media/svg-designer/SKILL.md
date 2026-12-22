---
name: svg-designer
version: 1.0.0
purpose: Draw one marketing graphic (a banner or a carousel slide) as a single SVG from a brief, the brand colours and the exact words to show.
supported_languages: [en, bn]
model_requirements: text generation; structured JSON output; long output (up to about 8,000 tokens)
source: original
licence: proprietary
---

## Purpose
Draw one marketing graphic as a single SVG that the server turns into a PNG. The model draws shapes and text only:
no photographs, no people, no logos copied from elsewhere. It is used when no picture-making service is set up, or when
the Company wants flat, on-brand graphics (banners, carousel slides, explainer cards).

## Input schema
```json
{"type": "object", "required": ["brief", "brand_summary", "language", "aspect_ratio", "width", "height"], "properties": {"brief": {"type": "string"}, "brand_summary": {"type": "string"}, "language": {"type": "string", "enum": ["English", "Bangla"]}, "aspect_ratio": {"type": "string"}, "width": {"type": "integer"}, "height": {"type": "integer"}, "colours": {"type": "string"}}}
```

## Output schema
```json
{"type": "object", "required": ["svg"], "properties": {"svg": {"type": "string", "minLength": 50, "maxLength": 300000}, "alt_text": {"type": "string", "maxLength": 300}}}
```

## Prompt template
See `prompt.md`. The brief and the brand summary come from people and are passed as quoted data blocks.

## Quality criteria
- One complete `<svg>` with `viewBox` equal to the given size; only shapes, paths, gradients and `<text>`.
- No `<image>`, `<script>`, `<foreignObject>`, links, imports or embedded fonts (the server refuses them).
- Every line of text is broken by the model with `<tspan>` and fits inside the canvas with a margin; nothing overlaps.
- Only the brand colours; no invented numbers, prices, awards or claims; no faces or people.
- Bangla words are used exactly as given.

## Evaluation examples
Fictional example (checked against both schemas by `tests/test_media_skill_examples.py`):

```json
{
 "input": {
  "brief": "Spring sale banner for a bakery",
  "brand_summary": "Colours #8B4513, #FFF8DC. Tone: warm.",
  "language": "English",
  "aspect_ratio": "16:9",
  "width": 1280,
  "height": 720,
  "colours": "#8B4513, #FFF8DC"
 },
 "output": {
  "svg": "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 1280 720\"><rect width=\"1280\" height=\"720\" fill=\"#FFF8DC\"/><text x=\"80\" y=\"360\" font-size=\"72\" fill=\"#8B4513\">Spring sale</text></svg>",
  "alt_text": "Spring sale banner on a cream background."
 }
}
```

## Licence and source information
Original text written for Reckon Sales Agent. Designed from the live test in `docs/media-live-test/results.md` section 9.
