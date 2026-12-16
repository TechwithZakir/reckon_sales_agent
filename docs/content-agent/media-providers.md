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
| Video | Google, Gemini API `gemini-omni-1.2-flash` (adapter `providers/video_google.py`, fakes-tested only) | Off until a Google key is added: site config `rsa_google_ai_api_key` (a Platform Settings field needs a lead-owned DocType change). Without it people see "Video is ready when a Google key is added." About $0.07 a second at 720p. OpenAI Sora 2 ended 2026-09-24. |

## Video vendors (read from the vendors' own pages on 2026-12-16)
**Chosen: Google.** One Google account for video, voice (Cloud TTS `bn-IN`) and Drive.

Correction to the earlier suggestion: **Veo 3.1 is no longer on the Gemini API.** Google shut `veo-3.1-generate-preview`,
`-fast-` and `-lite-` on 2026-10-22 (and Veo 3.0 and 2.0 on 2026-06-30) and names `gemini-omni-1.2-flash` as the
replacement, so the adapter uses that model with the same single Gemini API key. GA Veo 3.1 exists only on Vertex AI
(below), which needs a Google Cloud project, a service account and a storage bucket: not built.

| Vendor | Model ids | Length, ratios | Price (as read) | Gaps |
|---|---|---|---|---|
| **Google, Gemini API (built)** | `gemini-omni-1.2-flash` (released 2026-11-05, no shutdown date announced, paid tier only) | 3-15 s whole seconds (default 10), 9:16 and 16:9 only, 360p / 720p / 1080p / 4K (last two upscaled), up to 6 reference images, native audio | $12 per 1M video output tokens; 5,792 tokens/s at 720p = $0.07/s; 360p $0.023/s, 1080p $0.104/s, 4K $0.209/s (pricing page, verbatim) | not run against the real service; safety-block error shape, retention, rate limits not published on the pages read; prompts are English-evaluated, Bangla may vary |
| Google, Vertex AI (not built) | `veo-3.1-generate-001` and `veo-3.1-fast-generate-001` GA (retire 2027-05-04 or later), `veo-3.1-lite-generate-001` preview | 4/6/8 s, 9:16 and 16:9, 720p-4K (Fast and Lite to 1080p), region `us-central1` only | per clip: 3.1 $0.40 with audio / $0.20 without; Fast $0.10-0.12 with audio; Lite $0.05-0.08 (pricing page summary, verify) | REST and auth shape not read; service account needed |
| Runway API | `gen4.5`, `gen4_turbo`, `veo3.1`, `veo3.1_fast`, `kling_4_5`, `seedance2_5` and more | `kling_4_5`: 3-45 s, many ratios incl. 9:16 and 16:9 | credits at $0.01: `gen4_turbo` $0.05/s, `gen4.5` $0.12/s, `kling_4_5` $0.066-0.246/s, `veo3.1_fast` $0.10-0.15/s | rate limits, length for gen4 models |
| Luma | `ray-2`, `ray-flash-2` (current Ray 3.2 id not found) | duration example 5 s | not found | price, ratios |
| Kling direct | official API page unreadable; ids and prices only through Runway | | | all |

### How the Google adapter is wired
- `providers/video_google.py`: REST `POST https://generativelanguage.googleapis.com/v1beta/interactions`, key in the
  `x-goog-api-key` header only; asks for `delivery: "uri"` (advised above 4 MB), polls `files/<id>` until ACTIVE, then
  downloads; also reads inline base64. The key is never sent to any other host; errors never carry the key or prompt.
- Registry seed `google/gemini-omni-1.2-flash` (planning price $0.07/s). The service leaves it out of routing until
  `rsa_google_ai_api_key` is set (`VideoSettings.google_video_ready`), so nothing is started that cannot finish.
  The plain state text is "Video is ready when a Google key is added." (`video_google.readiness`).
- Owner steps: create a key in Google AI Studio on a paid-tier project, set `rsa_google_ai_api_key` in the site config,
  restart, then run one real 3 s clip on the sandbox before relying on it.

Runway is one key for several models (Kling, Veo, its own), so it keeps the code to one adapter. Building a
vendor adapter means a new `video_<vendor>.py` plus one line in `providers/video_factory.py`; nothing else changes.

## Notes for the Aura skill guides (add to `reckon_aura_theme` once its pending edits are committed)
- Check the vendor's deprecation page before pinning a model id: OpenAI ended `gpt-image-1`, `gpt-image-1.5` and Sora
  within one year, so seeded ids go stale. Registry rows can carry a retirement date (`RETIRES_ON`) so routing moves on
  by itself.
- One OpenAI key, entered once in Sales Agent Platform Settings (section OpenAI); providers read it through
  `providers/media/keys.py`, with the site config as an override.
- Video is Google (Gemini Omni Flash) once a Google key is set; until then the screens say "Video is ready when a Google key is added."

## Aura skill guide notes
For the Social Content Agent screens (add to `reckon_aura_theme` once its pending edits are committed):
- Every server call of the content pages goes through one table (`ENDPOINTS` in `public/js/content/content_core.js`). A test reads it and checks each name and verb against the whitelisted Python functions, so an endpoint rename fails a test, not a customer.
- A page built from guesses at an API shape needs the contract first; the real browser run found the calendar, hub and performance pages reading fields the server did not send. Read the contract's shapes, then write one reader function per list.
- Send times as an exact moment (ISO with `Z`), never as a bare local text; show them in the person's own clock.
- Ask what a paid action costs before doing it (`confirm: 0`, then `confirm: 1`), and give every failure a plain sentence plus Try again.
- A long job started from a page must survive a reload: keep the job id on the server (`media_requests`) and poll again on load; remember only finished ids in the browser.
- Pure functions (preview rules, calendar maths, HTML builders) live in files a Node test can load; the pages only wire them to the screen.
