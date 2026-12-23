"""Animated slide scenes for the video studio (pure: no Frappe, no browser, no model-written code).

A scene is a small typed ``SceneSpec`` (layout, headline, text, items, number). The model only fills these fields. The
page that is drawn is one of five FIXED templates written here; every piece of text is escaped and length-limited, and the
colours are checked hex values. Animation is plain CSS, driven by one number (``--t``, the time in seconds), so the
renderer can draw any frame without running a single script. The page loads nothing from outside.

The spec travels through the storyboard as readable lines (``spec_to_prompt`` / ``prompt_to_spec``), so a person can
review and edit a scene in the storyboard in plain words.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from reckon_sales_agent.contracts.errors import ValidationFailed

LAYOUTS = ("title", "bullets", "stat", "offer", "cta")
FPS = 20
MAX_SCENE_SECONDS = 10.0
MAX_FRAMES_PER_SCENE = 220            # 10 s at 20 frames a second, plus a little room
MAX_FRAMES_PER_JOB = 1300             # about 60 s
MAX_ITEMS = 4
LIMITS = {"headline": 70, "text": 160, "item": 60, "number": 14, "label": 60, "site": 60}
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
DEFAULT_COLOURS = ("#0F2A47", "#F5B700")           # deep blue and amber: readable on each other
FONT_STACK = ("'FreeSans','Noto Sans Bengali','Noto Sans','Hind Siliguri','Nikosh','DejaVu Sans',Arial,sans-serif")
SHAPES = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720), "4:5": (720, 900)}
FIELD_NAMES = ("Layout", "Headline", "Text", "Items", "Number", "Label", "Site", "Colours")


@dataclass(frozen=True)
class SceneSpec:
    layout: str = "title"
    headline: str = ""
    text: str = ""
    items: tuple[str, ...] = ()
    number: str = ""
    label: str = ""
    site: str = ""
    colours: tuple[str, ...] = field(default_factory=tuple)


def clean_text(value: object, limit: int) -> str:
    """Plain one-line text: no control characters or markup characters that mean something to a page, capped in length."""
    text = " ".join(str(value or "").replace("\r", " ").split())
    text = CONTROL.sub("", text).replace("<", "").replace(">", "").replace("|", "/")
    return text[:limit].strip()


def valid_colours(values) -> tuple[str, ...]:
    out = []
    for value in values or ():
        value = str(value or "").strip()
        match = re.search(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", value)
        if match and HEX.match(match.group(0)):
            out.append(match.group(0).upper())
    return tuple(dict.fromkeys(out))[:3]


def make_spec(layout: str = "title", headline: str = "", text: str = "", items=(), number: str = "", label: str = "",
              site: str = "", colours=()) -> SceneSpec:
    layout = layout if layout in LAYOUTS else "title"
    cleaned = tuple(x for x in (clean_text(i, LIMITS["item"]) for i in list(items or ())[:MAX_ITEMS]) if x)
    spec = SceneSpec(layout, clean_text(headline, LIMITS["headline"]), clean_text(text, LIMITS["text"]), cleaned,
                     clean_text(number, LIMITS["number"]), clean_text(label, LIMITS["label"]),
                     clean_text(site, LIMITS["site"]), valid_colours(colours))
    if not (spec.headline or spec.text or spec.items or spec.number):
        raise ValidationFailed("A scene needs some words to show.", "empty scene")
    return spec


def spec_to_prompt(spec: SceneSpec) -> str:
    """The readable lines stored as the scene's description (and edited by a person in the storyboard)."""
    rows = [("Layout", spec.layout), ("Headline", spec.headline), ("Text", spec.text),
            ("Items", " | ".join(spec.items)), ("Number", spec.number), ("Label", spec.label), ("Site", spec.site),
            ("Colours", ", ".join(spec.colours))]
    return "\n".join(f"{name}: {value}" for name, value in rows if value)[:1200] or "Layout: title"


def prompt_to_spec(prompt: str) -> SceneSpec:
    """Read the lines back. Anything that is not a known line becomes the headline, so an edited or odd description still
    shows its words."""
    found: dict[str, str] = {}
    loose = []
    for line in str(prompt or "").splitlines():
        match = re.match(r"^\s*(Layout|Headline|Text|Items|Number|Label|Site|Colours)\s*:\s*(.*)$", line, re.I)
        if match:
            found[match.group(1).title()] = match.group(2)
        elif line.strip():
            loose.append(line.strip())
    items = [x for x in found.get("Items", "").split("|") if x.strip()]
    headline = found.get("Headline") or (" ".join(loose))
    colours = re.findall(r"#[0-9a-fA-F]{3,6}\b", found.get("Colours", ""))
    try:
        return make_spec(found.get("Layout", "title").strip().lower(), headline, found.get("Text", ""), items,
                         found.get("Number", ""), found.get("Label", ""), found.get("Site", ""), colours)
    except ValidationFailed:
        return make_spec("title", "Reckon")


# --------------------------------------------------------------------------- colours

def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _rgb(colour: str) -> tuple[int, int, int]:
    c = colour.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def luminance(colour: str) -> float:
    r, g, b = _rgb(colour)
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@dataclass(frozen=True)
class Palette:
    background: str
    text: str
    accent: str


def palette_for(colours) -> Palette:
    """First brand colour is the background, the second the accent (when it is readable on it). The text is white or
    near-black, whichever reads better on the background."""
    given = valid_colours(colours) or DEFAULT_COLOURS
    background = given[0]
    text = "#FFFFFF" if contrast(background, "#FFFFFF") >= contrast(background, "#111111") else "#111111"
    accent = next((c for c in given[1:] if contrast(background, c) >= 3.0), None)
    if accent is None:
        accent = DEFAULT_COLOURS[1] if contrast(background, DEFAULT_COLOURS[1]) >= 3.0 else text
    return Palette(background, text, accent)


# --------------------------------------------------------------------------- timing

def frame_count(seconds: float, fps: int = FPS) -> int:
    if not isinstance(seconds, int | float) or seconds <= 0 or seconds > MAX_SCENE_SECONDS:
        raise ValidationFailed("A scene may last up to 10 seconds.", f"scene seconds {seconds!r}")
    return max(2, int(round(seconds * fps)))


def check_job_frames(scene_seconds: list[float], fps: int = FPS) -> int:
    total = sum(frame_count(s, fps) for s in scene_seconds)
    if total > MAX_FRAMES_PER_JOB:
        raise ValidationFailed("The video is too long to draw. Use a shorter video.", f"frames {total}")
    return total


# --------------------------------------------------------------------------- the page

def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _anim(name: str, delay: float, duration: float = 0.7) -> str:
    """CSS for one animated element at time ``--t`` (paused animation, shifted by the time)."""
    return (f"animation:{name} {duration}s cubic-bezier(.2,.7,.2,1) both paused;"
            f"animation-delay:calc({delay}s - var(--t) * 1s);")


def _font_size(text: str, big: int, small: int, width_chars: int) -> int:
    n = max(1, len(text))
    if n <= width_chars:
        return big
    return max(small, int(big * width_chars / n))


def build_scene_html(spec: SceneSpec, palette: Palette, width: int, height: int, seconds: float, t: float) -> str:
    """The complete page for one scene at time ``t`` (seconds from the scene's start). Pure and deterministic."""
    t = max(0.0, min(float(t), float(seconds)))
    portrait = height > width * 1.2
    unit = width / 720
    pad = int(60 * unit)
    head_max = int((84 if portrait else 76) * unit) if spec.layout != "stat" else int(60 * unit)
    head_min = int(50 * unit)
    wide = 20 if portrait else 30
    fade_out = max(0.0, seconds - 0.4)
    out_css = f"animation:out .4s linear both paused;animation-delay:calc({fade_out}s - var(--t) * 1s);"
    parts: list[str] = []
    headline = spec.headline
    if headline:
        size = _font_size(headline, head_max, head_min, wide)
        parts.append(f'<h1 style="font-size:{size}px;{_anim("up", 0.15)}">{_e(headline)}</h1>')
    if spec.layout == "stat" and spec.number:
        parts.insert(0, f'<div class="num" style="font-size:{int(200 * unit if portrait else 170 * unit)}px;'
                        f'{_anim("pop", 0.1, 0.9)}">{_e(spec.number)}</div>')
        if spec.label:
            parts.append(f'<p class="sub" style="{_anim("up", 0.6)}">{_e(spec.label)}</p>')
    if spec.layout == "offer" and (spec.number or spec.label):
        label = spec.label
        parts.append(f'<div class="badge" style="{_anim("pop", 0.5, 0.8)}">{_e(spec.number or label)}</div>')
        if spec.number and label:
            parts.append(f'<p class="sub" style="{_anim("up", 0.9)}">{_e(label)}</p>')
    if spec.text:
        parts.append(f'<p class="sub" style="{_anim("up", 0.55)}">{_e(spec.text)}</p>')
    if spec.layout == "bullets" and spec.items:
        rows = "".join(f'<li style="{_anim("slide", 0.9 + 0.45 * i)}">{_e(item)}</li>' for i, item in enumerate(spec.items))
        parts.append(f"<ul>{rows}</ul>")
    if spec.layout == "cta":
        site = spec.site or spec.label
        if site:
            parts.append(f'<div class="btn" style="{_anim("pop", 0.8, 0.8)}">{_e(site)}</div>')
    body = "".join(parts)
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<style>:root{{--t:{t:.4f};}}"
        "*{box-sizing:border-box;margin:0;padding:0}"
        f"html,body{{width:{width}px;height:{height}px;overflow:hidden;background:{palette.background};}}"
        f"body{{font-family:{FONT_STACK};color:{palette.text};}}"
        f".stage{{position:relative;width:{width}px;height:{height}px;display:flex;flex-direction:column;"
        f"justify-content:center;padding:{pad}px;gap:{int(26 * unit)}px;{out_css}}}"
        f".bar{{position:absolute;left:0;top:0;height:{int(14 * unit)}px;width:{width}px;background:{palette.accent};"
        f"transform-origin:left;{_anim('grow', 0, seconds)}}}"
        f".glow{{position:absolute;right:-{int(160 * unit)}px;top:-{int(160 * unit)}px;width:{int(520 * unit)}px;"
        f"height:{int(520 * unit)}px;border-radius:50%;background:{palette.accent};opacity:.16;{_anim('drift', 0, seconds)}}}"
        f"h1{{font-weight:800;line-height:1.15;letter-spacing:-.01em;overflow-wrap:anywhere}}"
        f".sub{{font-size:{int(38 * unit)}px;line-height:1.35;opacity:.92;overflow-wrap:anywhere}}"
        f".num{{font-weight:800;color:{palette.accent};line-height:1}}"
        f".badge{{align-self:flex-start;background:{palette.accent};color:{palette.background};font-weight:800;"
        f"font-size:{int(84 * unit)}px;padding:{int(14 * unit)}px {int(34 * unit)}px;border-radius:{int(18 * unit)}px}}"
        f".btn{{align-self:flex-start;background:{palette.accent};color:{palette.background};font-weight:800;"
        f"font-size:{int(46 * unit)}px;padding:{int(18 * unit)}px {int(40 * unit)}px;border-radius:{int(60 * unit)}px}}"
        f"ul{{list-style:none;display:flex;flex-direction:column;gap:{int(22 * unit)}px}}"
        f"li{{font-size:{int(44 * unit)}px;line-height:1.25;padding-left:{int(46 * unit)}px;position:relative;overflow-wrap:anywhere}}"
        f"li:before{{content:'';position:absolute;left:0;top:.38em;width:{int(24 * unit)}px;height:{int(24 * unit)}px;"
        f"border-radius:50%;background:{palette.accent}}}"
        "@keyframes up{from{opacity:0;transform:translateY(40px)}to{opacity:1;transform:none}}"
        "@keyframes slide{from{opacity:0;transform:translateX(-60px)}to{opacity:1;transform:none}}"
        "@keyframes pop{from{opacity:0;transform:scale(.6)}to{opacity:1;transform:none}}"
        "@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
        "@keyframes drift{from{transform:translate(0,0)}to{transform:translate(-60px,50px)}}"
        "@keyframes out{from{opacity:1}to{opacity:0}}"
        f"</style></head><body><div class=\"stage\"><div class=\"glow\"></div><div class=\"bar\"></div>{body}</div></body></html>")


ALLOWED_TAGS = {"html", "head", "meta", "style", "body", "div", "h1", "p", "ul", "li"}
ALLOWED_ATTRS = {"class", "style", "charset"}


class _PageChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bad: str | None = None
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.bad = f"tag {tag}"
        self._in_style = tag == "style"
        for name, value in attrs:
            if name not in ALLOWED_ATTRS:
                self.bad = f"attribute {name}"
            low = (value or "").lower()
            if name == "style" and ("url(" in low or "@import" in low or "expression(" in low):
                self.bad = "style value"

    def handle_endtag(self, tag):
        self._in_style = False

    def handle_data(self, data):
        if self._in_style and ("url(" in data.lower() or "@import" in data.lower()):
            self.bad = "style rule"


def check_page(page: str) -> None:
    """Safety net used by tests and the renderer: every tag and attribute of the page we draw is one of ours (no script,
    frames, links, images or outside loads). Visible text may contain anything; it is escaped."""
    checker = _PageChecker()
    checker.feed(page)
    checker.close()
    if checker.bad:
        raise ValidationFailed("The scene page is not safe to draw.", f"scene page has {checker.bad}")
