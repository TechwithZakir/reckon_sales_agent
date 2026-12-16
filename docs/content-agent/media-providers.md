# Content media providers (pictures, voice, subtitles, video)

Read from the vendors' own pages on 2026-12-15. Prices are USD and change; the seeded prices in
`providers/media/registry.py` and `providers/video_registry.py` are planning estimates unless marked verified.
Rules unchanged: the budget, the approval boundary and Drive-only storage. Keys are never printed or logged.

## Where the OpenAI key goes
Sales Agent Platform Settings, section **OpenAI**, field **OpenAI API key** (`openai_api_key`, a Password field).
The owner enters it once. A site-config key `rsa_openai_api_key` still overrides it (`providers/media/keys.py`).
Until a key is set, a sandbox keeps using the test provider (`rsa_media_allow_fake`). The fake provider is always
allowed when the site allows fakes, whatever the Brand Profile list says.

## What the code uses now
| Need | Default | Notes |
|---|---|---|
| Pictures | OpenAI `gpt-image-2.6-flare` (standard), `gpt-image-2.6-sunburst` (premium) | `gpt-image-1` ended 2026-10-23, `gpt-image-1.5` ended 2026-12-01, `gpt-image-2` ends 2027-02-10. Token priced: flare $8 / 1M image input tokens, $30 / 1M image output tokens. The registry holds a flat planning price per picture (flare 0.05, sunburst 0.15 UNVERIFIED). Sizes 1024x1024, 1536x1024, 1024x1536. Gemini stays as the second provider. |
| Voice | OpenAI `gpt-4o-mini-tts` / `tts-1-hd` until 2027-01-06, then Google TTS | OpenAI ends these on 2027-01-06 with no `/v1/audio/speech` replacement. The router stops picking them from that date (`RETIRES_ON`). Google TTS has the Bangla locale `bn-IN`. OpenAI voices are English-optimised; Bangla is not a listed language. |
| Subtitles (speech to text) | OpenAI `gpt-transcribe`, $0.0045 a minute | `whisper-1` and `gpt-4o-transcribe` end 2027-02-26. Bangla (`bn`) and segment timestamps are NOT confirmed for `gpt-transcribe`: test with a Bangla clip before relying on it. |
| Video | none (plain message "video not set up yet") | OpenAI Sora 2 and the Videos API were shut down on 2026-09-24 with no replacement. The owner chooses a vendor below. |

## Video vendors the owner can choose from
| Vendor | Model ids | Length, ratios | Price (as read) | Gaps |
|---|---|---|---|---|
| Google, Gemini API | `gemini-omni-1.2-flash` (Veo 3.1 preview ids were shut down 2026-10-22) | 3-15 s, 9:16 and 16:9, 360p-4K, audio on | about $0.07/s at 720p, $0.104/s at 1080p (from a summary, verify) | rate limits, GA status |
| Google, Vertex AI | `veo-3.1-generate-001` (GA), `veo-3.1-fast-generate-001`, `veo-3.1-lite-generate-001` (preview) | 4/6/8 s, 9:16 and 16:9, 720p-4K | per clip: 3.1 with audio $0.40, Fast with audio $0.10-0.12 (720p-1080p), Lite $0.05-0.08 (from a summary; duration basis unstated) | region us-central1 only |
| Runway API | `gen4.5`, `gen4_turbo`, `veo3.1`, `veo3.1_fast`, `kling_4_5`, `seedance2_5` and more | `kling_4_5`: 3-45 s, many ratios incl. 9:16 and 16:9 | credits at $0.01: `gen4_turbo` $0.05/s, `gen4.5` $0.12/s, `kling_4_5` $0.066-0.246/s, `veo3.1_fast` $0.10-0.15/s | rate limits, length for gen4 models |
| Luma | `ray-2`, `ray-flash-2` (current Ray 3.2 id not found) | duration example 5 s | not found | price, ratios |
| Kling direct | official API page unreadable; ids and prices only through Runway | | | all |

Runway is one key for several models (Kling, Veo, its own), so it keeps the code to one adapter. Building a
vendor adapter means a new `video_<vendor>.py` plus one line in `providers/video_factory.py`; nothing else changes.

## Notes for the Aura skill guides (add to `reckon_aura_theme` once its pending edits are committed)
- Check the vendor's deprecation page before pinning a model id: OpenAI ended `gpt-image-1`, `gpt-image-1.5` and Sora
  within one year, so seeded ids go stale. Registry rows can carry a retirement date (`RETIRES_ON`) so routing moves on
  by itself.
- One OpenAI key, entered once in Sales Agent Platform Settings (section OpenAI); providers read it through
  `providers/media/keys.py`, with the site config as an override.
- Video stays on the test provider until the owner picks a vendor; real use shows "video not set up yet".

## Aura skill guide notes
For the Social Content Agent screens (add to `reckon_aura_theme` once its pending edits are committed):
- Every server call of the content pages goes through one table (`ENDPOINTS` in `public/js/content/content_core.js`). A test reads it and checks each name and verb against the whitelisted Python functions, so an endpoint rename fails a test, not a customer.
- A page built from guesses at an API shape needs the contract first; the real browser run found the calendar, hub and performance pages reading fields the server did not send. Read the contract's shapes, then write one reader function per list.
- Send times as an exact moment (ISO with `Z`), never as a bare local text; show them in the person's own clock.
- Ask what a paid action costs before doing it (`confirm: 0`, then `confirm: 1`), and give every failure a plain sentence plus Try again.
- A long job started from a page must survive a reload: keep the job id on the server (`media_requests`) and poll again on load; remember only finished ids in the browser.
- Pure functions (preview rules, calendar maths, HTML builders) live in files a Node test can load; the pages only wire them to the screen.
