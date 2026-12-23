"""Video quality checks (RSA-706, pure functions over probe data). They measure facts and never replace the human
approval. A failed check is recorded on the revision (``quality_status = failed``), which blocks approval.
"""

from __future__ import annotations

from dataclasses import dataclass

from reckon_sales_agent.media.brand import BrandRules, banned_claims_in
from reckon_sales_agent.media.quality import FAIL, PASS, WARN, Check, QualityReport
from reckon_sales_agent.media.video.ffmpeg import ProbeInfo

MIN_SIDE = 240
DURATION_WARN, DURATION_FAIL = 0.08, 0.25          # relative difference from the planned length
ASPECT_FAIL = 0.05
MEAN_DB_MIN, MEAN_DB_QUIET = -50.0, -35.0          # below the first: silent; below the second: very quiet
PEAK_DB_CLIP, PEAK_DB_HOT = -0.1, -1.0
MAX_BYTES = 150 * 1024 * 1024
MIN_BYTES = 1024
ASPECTS = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0, "4:5": 4 / 5}
SYNC_WARN, SYNC_FAIL = 0.35, 1.0                   # seconds between the end of the picture and the end of the sound
FPS_MIN, FPS_MAX = 20.0, 61.0
VIDEO_CODECS, AUDIO_CODECS, PIX_FMTS = {"h264"}, {"aac"}, {"yuv420p", "yuvj420p"}


@dataclass(frozen=True)
class Expected:
    seconds: float
    aspect_ratio: str
    scene_count: int
    scenes_done: int
    with_voiceover: bool
    narration: str = ""
    visual_text: str = ""
    with_subtitles: bool = False
    subtitles_ok: bool = True
    with_music: bool = False


def check_video(probe: ProbeInfo, expected: Expected, loudness: tuple[float, float] | None,
                rules: BrandRules | None = None) -> QualityReport:
    report = QualityReport()
    add = report.checks.append
    if not probe.has_video:
        add(Check("video", FAIL, "The finished file has no picture."))
        return report
    # duration ----------------------------------------------------------------------------------------------
    gap = abs(probe.duration - expected.seconds) / max(expected.seconds, 0.1)
    if gap > DURATION_FAIL + 1e-9:
        add(Check("duration", FAIL, f"The video is {probe.duration:.1f} seconds long but {expected.seconds:.1f} "
                                    "were planned."))
    elif gap > DURATION_WARN + 1e-9:
        add(Check("duration", WARN, f"The video is {probe.duration:.1f} seconds, planned {expected.seconds:.1f}."))
    else:
        add(Check("duration", PASS, "Length matches the plan."))
    # size and shape -----------------------------------------------------------------------------------------
    if min(probe.width, probe.height) < MIN_SIDE:
        add(Check("resolution", FAIL, f"The picture is too small ({probe.width}x{probe.height})."))
    else:
        add(Check("resolution", PASS, f"{probe.width}x{probe.height}."))
    want = ASPECTS.get(expected.aspect_ratio, 0.0)
    have = probe.width / probe.height if probe.height else 0.0
    if want and abs(have - want) / want > ASPECT_FAIL:
        add(Check("shape", FAIL, f"The shape is not {expected.aspect_ratio} as asked."))
    # audio -------------------------------------------------------------------------------------------------
    if expected.with_voiceover:
        if not probe.has_audio:
            add(Check("audio", FAIL, "The voiceover is missing from the video."))
        elif loudness is None:
            add(Check("audio", WARN, "The sound level could not be measured. Listen before approving."))
        else:
            mean, peak = loudness
            if mean < MEAN_DB_MIN:
                add(Check("audio", FAIL, "The voiceover is silent."))
            elif peak >= PEAK_DB_CLIP:
                add(Check("audio", FAIL, "The voiceover is distorted (too loud)."))
            elif mean < MEAN_DB_QUIET:
                add(Check("audio", WARN, "The voiceover is very quiet."))
            elif peak > PEAK_DB_HOT:
                add(Check("audio", WARN, "The voiceover is close to too loud."))
            else:
                add(Check("audio", PASS, "Voiceover level is fine."))
    elif expected.with_music and not probe.has_audio:
        add(Check("audio", FAIL, "The background music is missing from the video."))
    # codec, frame rate and audio/video sync (7.4: validate codec and synchronisation) --------------------------
    if probe.video_codec and probe.video_codec not in VIDEO_CODECS:
        add(Check("codec", FAIL, "The picture format is not one that social platforms accept."))
    elif probe.pix_fmt and probe.pix_fmt not in PIX_FMTS:
        add(Check("codec", WARN, "The picture colour format may not play everywhere."))
    if probe.has_audio and probe.audio_codec and probe.audio_codec not in AUDIO_CODECS:
        add(Check("codec", FAIL, "The sound format is not one that social platforms accept."))
    if probe.fps and not FPS_MIN <= probe.fps <= FPS_MAX:
        add(Check("frame_rate", WARN, f"The frame rate ({probe.fps:g} per second) is unusual."))
    if probe.has_audio and probe.audio_duration and probe.video_duration:
        drift = abs(probe.audio_duration - probe.video_duration)
        if drift > SYNC_FAIL:
            add(Check("sync", FAIL, f"The sound and the picture end {drift:.1f} seconds apart."))
        elif drift > SYNC_WARN:
            add(Check("sync", WARN, f"The sound and the picture end {drift:.1f} seconds apart."))
        else:
            add(Check("sync", PASS, "Sound and picture are in step."))
    # scenes, subtitles, file size ----------------------------------------------------------------------------
    if expected.scenes_done < expected.scene_count:
        add(Check("scenes", FAIL, f"Only {expected.scenes_done} of {expected.scene_count} scenes were created."))
    if expected.with_subtitles and not expected.subtitles_ok:
        add(Check("subtitles", WARN, "Subtitles could not be added. Add them in your video editor if needed."))
    if probe.size > MAX_BYTES:
        add(Check("file_size", FAIL, "The video file is too large."))
    elif probe.size < MIN_BYTES:
        add(Check("file_size", FAIL, "The video file is almost empty."))
    # brand ---------------------------------------------------------------------------------------------------
    hits = banned_claims_in(f"{expected.narration} {expected.visual_text}", rules)
    if hits:
        add(Check("brand", FAIL, "The script uses a claim your brand rules forbid: " + "; ".join(hits[:3]) + "."))
    return report
