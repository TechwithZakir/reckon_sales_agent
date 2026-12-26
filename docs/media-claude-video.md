# Claude-planned animated-slide videos in Video Studio

Video Studio can make a real MP4 without any outside video model. Claude plans the video as short slides, the server draws
the slides in its own headless Chromium, FFmpeg turns the pictures into a clip, and the normal Video Studio steps (voice,
subtitles, logo, join, quality check, approval, Google Drive) run unchanged. Registry entry: **`reckon/html-scenes`**
("Animated slides", tier economy, priority 5, price 0 per second). A person picks it with **Quality: Lowest cost (animated slides)**.

## How a job runs
1. **Plan.** `media/video/service.create_storyboard` checks whether the request routes to `reckon/html-scenes`
   (`VideoStudioService._uses_html_scenes`). If so it runs the **`video-scene-designer`** skill (`skills/media/video-scene-designer`)
   through the Company's own AI (`get_llm(company, "video")`: AI quota, per-feature model, "AI is paused" rules, run log).
   Brief and brand are quoted data. The answer is typed JSON: scenes with a **layout** (title, bullets, stat, offer, cta),
   headline, text, items, number, label, site, narration and seconds. Any bad answer falls back to a plain plan built from the
   brief, with a note (`media/video/html_storyboard.py`).
2. **Scene lines.** Each scene is stored as readable lines in its description (`Layout: ...`, `Headline: ...`; brand colours as
   `Colours: #RRGGBB, ...`). A person can edit them in the storyboard; `html_scenes.prompt_to_spec` reads them back and
   re-cleans every value, so an edit cannot add markup.
3. **Approve.** Approving the storyboard is what reserves the money (0 for the slides themselves) and queues the job. For this
   service only one job per Company may be queued or running at a time (`VideoStudioService._html_busy`).
4. **Draw.** The worker (`frappe.enqueue`, the usual `run_video_job`; it re-checks Company, permission and reservations) calls
   `providers/video_html.HtmlSceneVideoProvider`. `media/video/html_clip.make_html_clip` allocates a scratch folder, draws every
   frame (`providers/media/render_html_video.render_frames`), calls `ffmpeg.encode_frames`, reads the MP4 bytes and **always
   releases the folder**. Nothing is kept on the server.
5. **Join and check.** The clip is a normal scene clip: the existing assembler normalises, joins, adds voice (only if a voice
   service is configured: no new paid provider was added), subtitles, text and logo; `check_video` runs; a person approves;
   the clip goes to Google Drive. Finish alert and run log are the same as for every video job.

## Safety
- **No model-written code ever runs.** The model only fills text fields. The page comes from five fixed templates
  (`media/video/html_scenes.build_scene_html`); all text is HTML-escaped, `<`, `>` and `|` are removed, colours are checked hex,
  lengths are capped. `check_page` parses the finished page and refuses any tag or attribute that is not ours (no script,
  frame, link, image, `url(`, `@import`).
- Chromium runs with **JavaScript off and every request refused**; the animation is plain CSS driven by one number (`--t`).
- FFmpeg runs in the existing isolated runner (`media/video/ffmpeg.py` is still the only module that starts a process); the frame
  pattern is a fixed name inside the job's own folder.
- Hard limits: scene 10 s, 220 frames per scene, 1300 frames per job, 20 frames a second, 240 s drawing deadline per scene,
  the bench-wide render lock (waits up to 10 minutes, then a plain "server is busy" error), one animated job per Company.
- Tenant: the Company comes from the server; rows are read by Company; the worker re-checks it.

## Server needs
Playwright with Chromium for the bench user, FFmpeg/ffprobe, and a font that covers Bangla for Bangla videos (GNU FreeSans is
enough). `build()` looks at all of this when it starts a service (`frappe_ports._html_ready`) and only routes the slides when they
can work. Site config switches: `rsa_video_html_off` (never use slides), and for the sandbox only `rsa_video_html_fake`
(fake drawer, used with the fake FFmpeg runner).

## Cost
The slides are free to draw. The AI plan costs about the same as one storyboard (a few thousand tokens), counted in the Company's
AI usage and shown in the run log.

## Not built
Voice-over audio (needs a voice service key; the text script is kept), an AI that looks at the finished frames and fixes
them, and SVG scenes through the graphics sanitiser (the five templates were enough for the first version).

## Logo on videos (every video service)
Videos follow the Brand screen as pictures do (`media/video/options.logo_setting`): the brand's place, width (at most 40%)
and margin. A place chosen on the Make a video form wins for that video. When the logo must be used and one is set, "No
logo" is refused. The logo is read before any scene is paid for. On tall videos a bottom logo stays at least 10% above
the edge, clear of the platform's buttons.
