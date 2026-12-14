"""Image processing for Media Studio: platform sizes, resizing, logo overlay, perceptual hash (blueprint 7.1, 7.3).

Pillow does the pixel work (it ships with Frappe). It is imported lazily inside the functions that need it, so the size
tables and the maths below work and are tested without it. Every function takes bytes and returns bytes: no file is
written here (temporary files belong to the job workspace), and the source picture is never changed in place.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from reckon_sales_agent.contracts.errors import ValidationFailed

MAX_SOURCE_PIXELS = 40_000_000          # refuse decompression bombs before decoding
MAX_OUTPUT_SIDE = 4096
HASH_SIZE = 8                           # 8x8 difference hash = 64 bits
NEAR_DUPLICATE_BITS = 6                 # hamming distance at or below this counts as "very similar"

LOGO_POSITIONS = ("top_left", "top_right", "bottom_left", "bottom_right", "centre")
DEFAULT_LOGO_POSITION = "bottom_right"
DEFAULT_LOGO_SCALE = 18.0               # % of the picture width
DEFAULT_LOGO_MARGIN = 5.0               # % of the shorter side kept free around the logo (safe margin)
MIN_MARGIN, MAX_MARGIN = 2.0, 20.0
MIN_SCALE, MAX_SCALE = 5.0, 40.0


@dataclass(frozen=True)
class SizePreset:
    key: str
    label: str
    width: int
    height: int
    aspect: str                         # one of the Media Studio aspect ratios

    @property
    def ratio(self) -> float:
        return self.width / self.height


# Platform presets (blueprint 7.1 "platform-specific sizes"). Pixel sizes are the platforms' published feed sizes;
# the owner should recheck them when a platform changes its specification.
PRESETS: dict[str, SizePreset] = {p.key: p for p in (
    SizePreset("square", "Square 1:1", 1080, 1080, "1:1"),
    SizePreset("portrait_4_5", "Portrait 4:5", 1080, 1350, "4:5"),
    SizePreset("story_9_16", "Story or Reel 9:16", 1080, 1920, "9:16"),
    SizePreset("landscape_16_9", "Landscape 16:9", 1920, 1080, "16:9"),
    SizePreset("link_1_91", "Link share 1.91:1", 1200, 628, "1.91:1"),
    SizePreset("instagram_feed", "Instagram feed post", 1080, 1350, "4:5"),
    SizePreset("instagram_story", "Instagram story", 1080, 1920, "9:16"),
    SizePreset("facebook_post", "Facebook post", 1200, 628, "1.91:1"),
    SizePreset("facebook_story", "Facebook story", 1080, 1920, "9:16"),
    SizePreset("linkedin_post", "LinkedIn post", 1200, 627, "1.91:1"),
    SizePreset("linkedin_square", "LinkedIn square", 1080, 1080, "1:1"),
    SizePreset("whatsapp_status", "WhatsApp status", 1080, 1920, "9:16"),
    SizePreset("whatsapp_share", "WhatsApp share", 1080, 1080, "1:1"),
)}
PLATFORMS = {
    "instagram": ("instagram_feed", "instagram_story", "square"),
    "facebook": ("facebook_post", "facebook_story", "square"),
    "linkedin": ("linkedin_post", "linkedin_square"),
    "whatsapp": ("whatsapp_status", "whatsapp_share"),
}
MAX_PRESETS_PER_REQUEST = 6


def preset(key: str) -> SizePreset:
    found = PRESETS.get(key)
    if found is None:
        raise ValidationFailed("That picture size is not available.", f"unknown preset {key!r}")
    return found


def expand_targets(keys: list[str]) -> list[SizePreset]:
    """Preset keys, or a platform name that stands for its presets. De-duplicated, order kept, bounded."""
    out: dict[str, SizePreset] = {}
    for key in keys or []:
        for member in PLATFORMS.get(key, (key,)):
            out.setdefault(member, preset(member))
    if not out:
        raise ValidationFailed("Choose at least one picture size.", "no presets")
    if len(out) > MAX_PRESETS_PER_REQUEST:
        raise ValidationFailed(f"Choose at most {MAX_PRESETS_PER_REQUEST} sizes at a time.", "too many presets")
    return list(out.values())


def crop_box(width: int, height: int, target_ratio: float, anchor: str = "centre") -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the largest region with ``target_ratio`` inside a width x height picture."""
    if width <= 0 or height <= 0 or target_ratio <= 0:
        raise ValidationFailed("This picture cannot be resized.", "bad dimensions")
    if width / height > target_ratio:                    # too wide: trim the sides
        new_w = max(1, round(height * target_ratio))
        left = (width - new_w) // 2
        return left, 0, left + new_w, height
    new_h = max(1, round(width / target_ratio))          # too tall: trim top and bottom
    top = 0 if anchor == "top" else (height - new_h) // 2
    return 0, top, width, top + new_h


def crop_loss(width: int, height: int, target_ratio: float) -> float:
    """Share of the picture a centre crop throws away (0..1). The resizer skill says: above 30% choose padding."""
    left, top, right, bottom = crop_box(width, height, target_ratio)
    return round(1 - ((right - left) * (bottom - top)) / (width * height), 4)


def logo_box(base: tuple[int, int], logo: tuple[int, int], position: str, scale_pct: float,
             margin_pct: float) -> tuple[int, int, int, int]:
    """(x, y, w, h) for the logo: scaled to ``scale_pct`` of the width (never above 40% of either side), kept inside
    the safe margin on every side. Pure maths so the rule is tested without Pillow."""
    if position not in LOGO_POSITIONS:
        raise ValidationFailed("Choose where the logo goes.", f"position {position!r}")
    base_w, base_h = base
    logo_w, logo_h = logo
    if min(base_w, base_h, logo_w, logo_h) <= 0:
        raise ValidationFailed("This picture cannot be used.", "bad dimensions")
    scale = min(max(float(scale_pct), MIN_SCALE), MAX_SCALE)
    margin = round(min(base_w, base_h) * min(max(float(margin_pct), MIN_MARGIN), MAX_MARGIN) / 100)
    width = max(1, round(base_w * scale / 100))
    height = max(1, round(width * logo_h / logo_w))
    limit_h = round(base_h * MAX_SCALE / 100)
    if height > limit_h:
        height = limit_h
        width = max(1, round(height * logo_w / logo_h))
    free_w, free_h = base_w - 2 * margin, base_h - 2 * margin
    if width > free_w or height > free_h:                # tiny picture: shrink to fit inside the margins
        ratio = min(free_w / width, free_h / height)
        if ratio <= 0:
            raise ValidationFailed("This picture is too small for a logo.", "no room for logo")
        width, height = max(1, int(width * ratio)), max(1, int(height * ratio))
    left = margin if position.endswith("left") else base_w - margin - width if position.endswith("right") \
        else (base_w - width) // 2
    top = margin if position.startswith("top") else base_h - margin - height if position.startswith("bottom") \
        else (base_h - height) // 2
    return left, top, width, height


def _pil():
    try:
        from PIL import Image
    except ImportError:                                  # pragma: no cover - Frappe always ships Pillow
        raise ValidationFailed("Picture editing is not available on this server.", "Pillow missing") from None
    return Image


def pillow_available() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


def _open(data: bytes):
    Image = _pil()
    try:
        image = Image.open(io.BytesIO(data))
        if image.width * image.height > MAX_SOURCE_PIXELS:
            raise ValidationFailed("This picture is too large to edit.", "pixel limit")
        image.load()
    except ValidationFailed:
        raise
    except Exception:  # noqa: BLE001 - corrupt or unsupported file
        raise ValidationFailed("This picture could not be opened.", "pillow open failed") from None
    return image


def _encode(image, mime: str) -> tuple[bytes, str]:
    out = io.BytesIO()
    if mime == "image/jpeg":
        image.convert("RGB").save(out, "JPEG", quality=92, optimize=True)
        return out.getvalue(), "image/jpeg"
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), "image/png"


def resize_to_preset(data: bytes, target: SizePreset, method: str = "auto",
                     background: tuple[int, int, int] = (255, 255, 255)) -> tuple[bytes, str, str]:
    """Fit a picture to a preset. Returns (bytes, mime, method used). ``auto`` crops when the crop loses at most 30%
    of the picture, otherwise pads with the background colour so nothing important is cut off. The source is not
    modified. Output is capped at MAX_OUTPUT_SIDE."""
    Image = _pil()
    image = _open(data)
    mime = "image/jpeg" if (image.format or "").upper() == "JPEG" else "image/png"
    width, height = image.size
    scale = min(1.0, MAX_OUTPUT_SIDE / max(target.width, target.height))
    out_w, out_h = max(1, round(target.width * scale)), max(1, round(target.height * scale))
    if method == "auto":
        method = "crop_centre" if crop_loss(width, height, target.ratio) <= 0.30 else "pad_background"
    if method in ("crop_centre", "crop_top"):
        box = crop_box(width, height, target.ratio, "top" if method == "crop_top" else "centre")
        result = image.convert("RGBA").crop(box).resize((out_w, out_h), Image.LANCZOS)
    elif method == "pad_background":
        fitted = image.convert("RGBA")
        fitted.thumbnail((out_w, out_h), Image.LANCZOS)
        result = Image.new("RGBA", (out_w, out_h), (*background, 255))
        result.paste(fitted, ((out_w - fitted.width) // 2, (out_h - fitted.height) // 2), fitted)
    else:
        raise ValidationFailed("That way of fitting a picture is not available.", f"method {method!r}")
    blob, mime = _encode(result, mime)
    return blob, mime, method


def overlay_logo(base: bytes, logo: bytes, position: str = DEFAULT_LOGO_POSITION,
                 scale_pct: float = DEFAULT_LOGO_SCALE, margin_pct: float = DEFAULT_LOGO_MARGIN) -> tuple[bytes, str]:
    """Paste the customer's own logo onto a picture inside the safe margin. The logo is only scaled, never redrawn, so
    its details stay exactly as supplied. Returns (bytes, mime)."""
    Image = _pil()
    picture, mark = _open(base), _open(logo)
    mime = "image/jpeg" if (picture.format or "").upper() == "JPEG" else "image/png"
    left, top, width, height = logo_box(picture.size, mark.size, position, scale_pct, margin_pct)
    mark = mark.convert("RGBA").resize((width, height), Image.LANCZOS)
    canvas = picture.convert("RGBA")
    canvas.alpha_composite(mark, (left, top))
    return _encode(canvas, mime)


def dominant_background(data: bytes) -> tuple[int, int, int]:
    """Edge colour used for padding: the average of the four corners."""
    image = _open(data).convert("RGB")
    w, h = image.size
    corners = [image.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    return tuple(sum(c[i] for c in corners) // 4 for i in range(3))


def perceptual_hash(data: bytes) -> str:
    """64-bit difference hash as 16 hex characters, or '' when the picture cannot be read. Two pictures that look the
    same (resized, recompressed) differ by only a few bits; ``hamming`` compares them."""
    try:
        Image = _pil()
        grey = _open(data).convert("L").resize((HASH_SIZE + 1, HASH_SIZE), Image.LANCZOS)
    except ValidationFailed:
        return ""
    pixels = list(grey.tobytes())
    bits = 0
    for row in range(HASH_SIZE):
        for col in range(HASH_SIZE):
            left, right = pixels[row * (HASH_SIZE + 1) + col], pixels[row * (HASH_SIZE + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    if not a or not b or len(a) != len(b):
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def nearest(hash_value: str, known: set[str] | frozenset[str]) -> int:
    """Smallest distance to any known hash (64 when there is nothing to compare)."""
    return min((hamming(hash_value, other) for other in known), default=64) if hash_value else 64
