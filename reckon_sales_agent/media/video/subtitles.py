"""Subtitles (RSA-705, pure): timed segments to SRT and VTT, timing validation, and the retention rule.

Retention: subtitle text is derived from the narration and the transcription. It lives only in the job's temporary
workspace and is deleted with it. The database keeps counts, never text. A transcript is kept longer only when the
person chooses to store it as a Google Drive asset (``retention_rule``); this module never writes anywhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from reckon_sales_agent.contracts.errors import ValidationFailed

MAX_SEGMENTS = 200
MAX_TEXT = 200
MIN_SPAN = 0.2
TOLERANCE = 0.5           # seconds a segment may run past the video end before it is rejected
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


def clean_text(text: str) -> str:
    """One line of plain subtitle text: no control characters, no arrow markers, no markup, collapsed spaces."""
    text = CONTROL.sub(" ", text or "").replace("-->", "->").replace("<", "").replace(">", "").replace("&", "and")
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


def to_segments(raw: list[tuple[float, float, str]]) -> list[Segment]:
    out = []
    for start, end, text in raw:
        try:
            out.append(Segment(float(start), float(end), clean_text(str(text))))
        except (TypeError, ValueError):
            raise ValidationFailed("The subtitle timing could not be read.", "segment not numeric") from None
    return out


def validate_segments(segments: list[Segment], total_seconds: float | None = None) -> None:
    """Raises ValidationFailed (plain words) unless every segment has real text, runs forward, does not overlap the
    previous one and ends within the video."""
    if not segments:
        raise ValidationFailed("There are no subtitles to add.", "no segments")
    if len(segments) > MAX_SEGMENTS:
        raise ValidationFailed("There are too many subtitle lines.", "too many segments")
    previous_end = 0.0
    for index, seg in enumerate(segments, 1):
        for value in (seg.start, seg.end):
            if value != value or value in (float("inf"), float("-inf")):
                raise ValidationFailed("The subtitle timing is not valid.", f"segment {index} not finite")
        if not seg.text:
            raise ValidationFailed("A subtitle line is empty.", f"segment {index} empty")
        if seg.start < 0 or seg.end - seg.start < MIN_SPAN:
            raise ValidationFailed("A subtitle line is too short or starts before the video.", f"segment {index} span")
        if seg.start < previous_end - 1e-6:
            raise ValidationFailed("Subtitle lines overlap.", f"segment {index} overlaps")
        if total_seconds is not None and seg.end > total_seconds + TOLERANCE:
            raise ValidationFailed("A subtitle line runs past the end of the video.", f"segment {index} past end")
        previous_end = seg.end


def fit_to_duration(segments: list[Segment], total_seconds: float) -> list[Segment]:
    """Clamp the last lines to the video length and drop any that would start after it."""
    out = []
    for seg in segments:
        if seg.start >= total_seconds - MIN_SPAN:
            continue
        out.append(Segment(seg.start, min(seg.end, total_seconds), seg.text))
    return out


def split_narration(text: str, start: float, end: float) -> list[Segment]:
    """Timed lines from known words: sentences share the span by length. Used when no transcription is available."""
    parts = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", clean_text(text)) if s.strip()]
    if not parts or end <= start:
        return []
    total, clock, out = sum(len(p) for p in parts), start, []
    for part in parts:
        span = (end - start) * len(part) / total
        out.append(Segment(round(clock, 3), round(clock + span, 3), part))
        clock += span
    return out


def _clock(seconds: float, comma: bool) -> str:
    ms = int(round(seconds * 1000))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{',' if comma else '.'}{millis:03d}"


def to_srt(segments: list[Segment]) -> str:
    validate_segments(segments)
    return "\n".join(f"{i}\n{_clock(s.start, True)} --> {_clock(s.end, True)}\n{s.text}\n"
                     for i, s in enumerate(segments, 1))


def to_vtt(segments: list[Segment]) -> str:
    validate_segments(segments)
    body = "\n".join(f"{i}\n{_clock(s.start, False)} --> {_clock(s.end, False)}\n{s.text}\n"
                     for i, s in enumerate(segments, 1))
    return "WEBVTT\n\n" + body


def retention_rule(stored_as_drive_asset: bool) -> str:
    """What happens to subtitle text after the job: ``keep_in_drive`` only when stored as a Drive asset."""
    return "keep_in_drive" if stored_as_drive_asset else "discard_with_workspace"
