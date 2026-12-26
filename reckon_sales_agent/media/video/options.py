"""Video Studio options beyond the frozen request: text overlays, logo placement, voice choice, pronunciation guidance
and the target platform (pure; validates everything the FFmpeg and voice steps later use).

Overlay text is plain text, at most 80 characters, no control characters; it reaches FFmpeg only through a file.
The lexicon is an optional word -> spoken-form list applied to the voiceover text only (never to subtitles or the
storyboard), so a brand or product name is read the way the business wants.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.contracts.video import Storyboard
from reckon_sales_agent.media import imaging
from reckon_sales_agent.media.video.ffmpeg import LOGO_POSITIONS, TEXT_POSITIONS
from reckon_sales_agent.media.video.music import CHOICES as MUSIC_CHOICES
from reckon_sales_agent.media.video.presets import PLATFORMS

MAX_OVERLAYS = 6
MAX_OVERLAY_CHARS = 80
MAX_LEXICON = 50
VOICE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,79}$")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
LOGO_CHOICES = ("none", *LOGO_POSITIONS)          # an empty choice means: where the Brand screen says
BANGLA_RANGE = re.compile(r"[ঀ-৿]")


@dataclass(frozen=True)
class OverlayText:
    text: str
    position: str = "bottom"
    scene: int | None = None          # None = the whole video; otherwise only while that scene plays


@dataclass
class VideoOptions:
    voice: str = ""
    lexicon: dict[str, str] = field(default_factory=dict)
    overlays: list[OverlayText] = field(default_factory=list)
    logo_position: str = ""
    platform: str = ""
    music: str = "none"

    def to_json(self) -> str:
        return json.dumps({"voice": self.voice, "lexicon": self.lexicon, "logo_position": self.logo_position,
                           "platform": self.platform, "music": self.music, "overlays": [o.__dict__ for o in self.overlays]},
                          ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, text: str | None) -> VideoOptions:
        if not text:
            return cls()
        return parse_options(json.loads(text))


def _clean_line(value: object, limit: int, what: str) -> str:
    if not isinstance(value, str):
        raise ValidationFailed(f"{what} must be text.", f"{what} type")
    text = " ".join(value.split())
    if not text or len(text) > limit or CONTROL.search(value.replace("\n", " ")):
        raise ValidationFailed(f"{what} must be 1 to {limit} characters.", f"{what} length or characters")
    return text


def parse_options(raw: dict | None) -> VideoOptions:
    """Validate loose input (from the API or a stored job) into ``VideoOptions``. Plain errors."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ValidationFailed("The video options are not valid.", "options type")
    voice = str(raw.get("voice") or "").strip()
    if voice and not VOICE_NAME.match(voice):
        raise ValidationFailed("That voice name is not valid.", "voice name")
    lexicon_in = raw.get("lexicon") or {}
    if not isinstance(lexicon_in, dict) or len(lexicon_in) > MAX_LEXICON:
        raise ValidationFailed(f"Pronunciation guidance can have up to {MAX_LEXICON} words.", "lexicon size")
    lexicon = {_clean_line(k, 40, "A word"): _clean_line(v, 60, "A spoken form") for k, v in lexicon_in.items()}
    logo = str(raw.get("logo_position") or "")
    if logo and logo not in LOGO_CHOICES:
        raise ValidationFailed("Choose where the logo goes.", f"logo position {logo!r}")
    platform = str(raw.get("platform") or "")
    if platform and platform not in PLATFORMS:
        raise ValidationFailed("Choose where the video will be shown.", f"platform {platform!r}")
    music = str(raw.get("music") or "none")
    if music not in MUSIC_CHOICES:
        raise ValidationFailed("Choose the background music from the list.", f"music {music!r}")
    overlays_in = raw.get("overlays") or []
    if not isinstance(overlays_in, list) or len(overlays_in) > MAX_OVERLAYS:
        raise ValidationFailed(f"Use at most {MAX_OVERLAYS} text overlays.", "overlay count")
    overlays = []
    for item in overlays_in:
        if not isinstance(item, dict):
            raise ValidationFailed("A text overlay is not valid.", "overlay type")
        position = str(item.get("position") or "bottom")
        if position not in TEXT_POSITIONS:
            raise ValidationFailed("Choose top, centre or bottom for the text.", f"overlay position {position!r}")
        scene = item.get("scene")
        if scene is not None:
            if isinstance(scene, bool) or not isinstance(scene, int) or scene < 1:
                raise ValidationFailed("A text overlay points to a scene that does not exist.", "overlay scene")
        overlays.append(OverlayText(_clean_line(item.get("text"), MAX_OVERLAY_CHARS, "Overlay text"), position, scene))
    return VideoOptions(voice, lexicon, overlays, logo, platform, music)


@dataclass(frozen=True)
class LogoSetting:
    position: str
    scale_pct: float
    margin_pct: float


def logo_forced(brand: dict) -> bool:
    """The brand rules say the logo must be used and there is a logo to use (the rule pictures follow)."""
    return bool(brand.get("logo_required") and brand.get("logo_drive_file_id"))


def brand_logo_position(brand: dict) -> str:
    position = str(brand.get("logo_position") or "")
    return position if position in LOGO_POSITIONS else imaging.DEFAULT_LOGO_POSITION


def logo_setting(requested: str, brand: dict) -> LogoSetting | None:
    """Whether and how the logo goes on a video. ``brand`` is the Brand Profile row. A place chosen for this video wins
    over the brand's place; width and margin are always the brand's. "none" is ignored when the logo is required (the
    rule may have been switched on after the plan was written). No logo file: nothing to add."""
    if not brand.get("logo_drive_file_id") or (requested == "none" and not logo_forced(brand)):
        return None
    margin = brand.get("logo_margin_pct")
    margin = imaging.DEFAULT_LOGO_MARGIN if margin is None else float(margin)
    scale = float(brand.get("logo_scale_pct") or imaging.DEFAULT_LOGO_SCALE)
    return LogoSetting(requested if requested in LOGO_POSITIONS else brand_logo_position(brand),
                       min(max(scale, imaging.MIN_SCALE), imaging.MAX_SCALE),
                       min(max(margin, imaging.MIN_MARGIN), imaging.MAX_MARGIN))


def check_logo(options: VideoOptions, brand: dict) -> None:
    if options.logo_position == "none" and logo_forced(brand):
        raise ValidationFailed("Your brand rules need the logo. Choose where it goes.", "required logo set to none")


def check_against(options: VideoOptions, board: Storyboard) -> None:
    """Overlays and platform must fit the storyboard (re-checked when the storyboard is edited)."""
    numbers = {s.no for s in board.scenes}
    for item in options.overlays:
        if item.scene is not None and item.scene not in numbers:
            raise ValidationFailed("A text overlay points to a scene that does not exist.", f"overlay scene {item.scene}")
    if options.platform:
        preset = PLATFORMS[options.platform]
        if preset.aspect_ratio != board.aspect_ratio:
            raise ValidationFailed(f"{preset.label} needs a {preset.aspect_ratio} video. Change the shape or the "
                                   "place.", "platform aspect mismatch")
        if sum(s.seconds for s in board.scenes) > preset.max_seconds:
            raise ValidationFailed(f"{preset.label} allows at most {preset.max_seconds} seconds.", "platform length")


def overlay_windows(options: VideoOptions, board: Storyboard) -> list[tuple[OverlayText, float, float]]:
    """(overlay, start, end) in seconds on the finished video's timeline."""
    starts, clock = {}, 0.0
    for scene in sorted(board.scenes, key=lambda x: x.no):
        starts[scene.no] = (clock, clock + scene.seconds)
        clock += scene.seconds
    out = []
    for item in options.overlays:
        begin, end = starts[item.scene] if item.scene is not None else (0.0, clock)
        out.append((item, round(begin + 0.2, 3), round(max(end - 0.2, begin + 0.5), 3)))
    return out


def wrap_text(text: str, width: int = 22) -> str:
    """Hard-wrap an overlay so it stays inside the safe area (words are kept whole where they fit)."""
    lines, line = [], ""
    for word in text.split():
        while len(word) > width:                      # a very long word is split
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:width])
            word = word[width:]
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return "\n".join(lines[:4])


def is_bangla(text: str) -> bool:
    return bool(BANGLA_RANGE.search(text))


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    """Replace whole words (case-insensitive) with their spoken form. Longest words first so phrases win."""
    for word in sorted(lexicon, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", lambda _m, s=lexicon[word]: s, text, flags=re.IGNORECASE)
    return text
