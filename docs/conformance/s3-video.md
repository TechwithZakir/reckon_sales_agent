# S3 video and voice: design conformance (checked 2026-12-14)

Status: done / partial / missing. Evidence is a file or test in this repo.

| Design | Requirement | Status | Evidence | Notes |
|---|---|---|---|---|
| 7.1 Video | Durations 10/15/20/30 s | done | `media/video/presets.py`, `StudioServiceTests.test_target_duration_must_be_a_design_preset` | enforced in the service; contract keeps 5-60 |
| 7.1 | Video brief, storyboard | done | `storyboard.py`, `test_video_storyboard_llm.py` | AI writer via skill, 1 retry, plain fallback note, Company AI quota (`llm_port.py`) |
| 7.1 | Scene generation | done | `service._one_scene`, `SceneRevisionTests` | fake providers only; no real video vendor (OpenAI Videos API shut down 2026-09-24) |
| 7.1 | Product shots | partial | reference assets passed to the provider | no dedicated product-shot step |
| 7.1 | Text overlays | done | `options.py`, `ffmpeg.build_overlay_args`, `test_video_real_ffmpeg.py` | text only in files; safe positions |
| 7.1 | Voiceover, subtitles | done | `service._voice/_subtitles` | burn-in with soft fallback tested on real FFmpeg |
| 7.1 | Logo placement | done | `service._fetch_logo`, overlay filter | logo read from the Company's Drive, PNG/JPEG checked |
| 7.1 | Assembly | done | `Assembler.assemble` | one render at a time, lock with expiry |
| 7.1 | Platform output | done | `presets.PLATFORMS`, `queue_platform_version` | 4:5 only as derived revision (contract lacks 4:5) |
| 7.1 | Quality validation | done | `quality.py` | codec, pixel format, fps, A/V sync, size, duration, shape |
| 7.1 Voice | Scripts, TTS | done | `voiceover-writer` skill, TTS adapters | |
| 7.1 Voice | Language and voice selection | done | `voices()` on each TTS adapter, `VideoOptions.voice` | Bangla = Google `bn-IN` (no `bn-BD` exists) |
| 7.1 Voice | Pronunciation guidance | done | `options.apply_lexicon` | voice text only |
| 7.1 Voice | Audio processing | done | `build_voice_clean_args` | trim silence + loudnorm (single pass) |
| 7.1 Voice | Subtitle generation | done | `subtitles.py` | STT timing, narration timing fallback |
| 7.4 | Add approved logos and overlays | done | see above | |
| 7.4 | Normalise audio and video | done | `build_normalize_args`, `build_voice_clean_args` | two-pass loudnorm not implemented |
| 7.4 | Validate duration, codec, size, dimensions, sync | done | `quality.py`, `ProbeAndQualityTests` | ffprobe-based real test skipped locally (no ffprobe) |
| 7.4 | FFmpeg isolated, timeouts | done | `SubprocessRunner` | process, not container |
| 15.4 | Restrict network | done | `-protocol_whitelist file` on every input; real test | |
| 15.4 | Path traversal, no shell | done | `safe_name`, `test_path_traversal_*` | |
| 15.4 | Clean temp files | done | workspace release; scene workspaces after Drive | |
| 16.1 | Video metrics | done | `media/video/metrics.py` | shape in module docstring |
| Open | Real video vendor; real Google TTS call; Google prices | missing | | owner decisions |
