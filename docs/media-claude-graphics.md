# Claude-drawn graphics in Media Studio

Claude has no image model, but it draws good flat graphics (banners, carousel slides, explainer cards) as SVG. Media Studio
now has an image service for that: **`anthropic/claude-svg-designer`** ("Claude-drawn graphic").

## How a job runs
1. The job is routed like any other (`providers/media/routing.py`). A service is only a candidate when it can work here
   (`media/frappe_ports._provider_ready`): OpenAI and Gemini need their key, the Claude-drawn one needs the Company's AI to be on
   (and, for Bangla, a Bangla-capable font on the server). So with no image key, Claude-drawn graphics are chosen; with a key,
   the real image model keeps its place (the Claude-drawn one is an economy-tier fallback, priority 30).
2. The media service runs the **`svg-designer`** skill through the Company's own AI (`get_llm(company, "media")`): the Company's
   AI quota, model setting, pause-on-billing/usage-limit and `llm` usage rows all apply. The brief and brand summary are quoted
   data, never instructions.
3. `media/svg_safety.sanitize_svg` keeps only shapes, paths, text and gradients. An `<image>`, link, script, event handler,
   style import, entity or oversized drawing is refused (`SvgRejected`) and never rendered.
4. `providers/media/render_svg.render_svg` draws the clean SVG to a PNG with the server's headless Chromium (Playwright,
   JavaScript off, every request refused). Sizes: 1:1 1080x1080, 4:5 1080x1350, 9:16 1080x1920, 16:9 1280x720, 1.91:1 1200x628.
5. The normal quality check, approval and Google Drive save run unchanged. Nothing is kept on the server and no picture is sent
   to Claude.

## What it is good for, and not
Flat, on-brand graphics with exact words (banners, slides, process cards) in English and Bangla. Not photographs, not people, no
reference pictures (`supports_reference` is false). The AI quality check still reads rules only: text that is cut off or
overlapping is not detected by the app, so a person approves every picture (the approval gate stays).

## Server needs (checked on erpdev, 22 Dec 2026)
Playwright with Chromium for the bench user (present on erpdev: `chromium-1248`), and a font that covers Bangla for Bangla
graphics (GNU FreeSans is enough; the renderer looks for font file names, it does not start a process). Without Chromium a job
fails with "Drawing pictures is not set up on the server yet".

## Cost (live test, `docs/media-live-test/results.md` section 9)
About USD 0.03 per graphic on sonnet-5-5, USD 0.12 on opus-5-5. The registry holds a flat planning price of USD 0.05; the real
cost is the AI text cost, counted in the Company's AI usage. Set the `media` model per feature in Platform Settings; opus gives
richer banners, sonnet is enough for slides.

## Not built yet
A review loop (render, look, fix, max 2 rounds) needs image input in the AI provider layer; it was not tested.

## Preview on the Media Asset form (22 Dec 2026)

The player on the Media Generation Job, Video Generation Job and Media Asset forms used to be loaded a moment after the
form's first refresh, so on a freshly opened form it never appeared. `rsa_run_log.js` (the script Frappe loads for those forms)
now waits for the player and mounts it at the top of the form on every refresh. An asset with no Drive file and no waiting
draft shows "This file is not stored in Drive yet."; Drive off shows "Google Drive is not connected, so the file cannot be
shown." File size: video assets now record it when made, and the form reads it from the current version when the field is 0.
A picture that cannot be loaded (Your pictures, the form) shows "Picture cannot be shown" with its file name instead of a broken
image icon; no Drive link ever reaches the browser. Manual check on erpdev: open a Media Asset with a Drive file, an asset
with no Drive id, and a tiny test picture in Media Studio > Your pictures.

## Fixes after the live test (22 Dec 2026)
- **No picture-description step.** When the picture service is the Claude-drawn one, the `image-prompt-engineer` call is skipped
  (the `svg-designer` skill is itself the prompt writer). The service is now chosen before the prompt step. The run log shows a
  "Skipped" note. This saves two paid AI calls per picture that always failed. Other services are unchanged.
- **One more try for a refused drawing.** If the safety clean-up refuses the SVG, the AI is asked once more. Each refusal is written
  to the run log ("The AI drawing was refused", with the short reason, never the drawing). Two refusals fail the job plainly.
- **Plain run-log label.** The drawing call is shown as "Drawing the graphic" (was "Asking the AI for help").
- **No flat picture price.** The registry's USD 0.05 stays as the planning estimate (the budget reservation), but the cost booked
  and shown for a Claude-drawn picture is the real AI cost only, so the run log total is no longer about double.
- **Warning for a test-only setup.** If a business's allowed AI services hold only the test picture maker (`fake`), the Brand screen
  shows a warning (`services_warning` from `get_brand_profile`) and the run log of a job that used the test maker says why.
  The setting is data: an administrator clears it on the Brand screen.
