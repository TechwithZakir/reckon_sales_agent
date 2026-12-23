"""Automatic quality checks on a generated image (pure functions; RSA-508). No Pillow, no Frappe, no network.

They measure facts: file type, dimensions, size, shape against the request, duplicates of earlier images, and (PNG
only) whether the brand colours appear. They never replace the human approval. Logo presence cannot be measured
without a vision model, so a company that requires a logo gets a "check by a person" note, not a pass.
"""

from __future__ import annotations

import hashlib
import re
import struct
import zlib
from dataclasses import dataclass, field

from reckon_sales_agent.contracts.errors import ValidationFailed

PASS, WARN, FAIL, INFO = "pass", "warn", "fail", "info"
MIN_SIDE, MAX_SIDE = 256, 8192
MAX_BYTES = 20 * 1024 * 1024
ASPECT_WARN, ASPECT_FAIL = 0.03, 0.35       # relative difference from the requested shape
MAX_DECODE_PIXELS = 4_000_000
COLOUR_DISTANCE, COLOUR_MIN_SHARE = 60.0, 0.01
RATIOS = {"1:1": 1.0, "4:5": 0.8, "9:16": 9 / 16, "16:9": 16 / 9, "1.91:1": 1.91}
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
RECOMMENDED_LONG_SIDE = 1024                # below this a social picture looks soft (warning only)
# The brief asks for words inside the picture: image models often misspell or distort them (blueprint 7.3).
TEXT_REQUEST = re.compile(r"\"[^\"]{2,}\"|“[^”]{2,}”|\b(text|headline|slogan|caption|tagline|words?|wording|lettering|"
                          r"typography)\b|লেখা", re.I)
HUMAN_REVIEW = "Human review required for brand-critical content."


@dataclass(frozen=True)
class ImageFacts:
    mime: str
    width: int
    height: int
    size: int
    sha256: str

    def as_text(self) -> str:
        return f"{self.width}x{self.height} pixels, {self.size} bytes, {self.mime}"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    message: str


@dataclass
class QualityReport:
    checks: list[Check] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)    # why a person must look at it (blueprint 7.3)
    phash: str = ""                                            # perceptual hash, '' when Pillow is not available

    @property
    def human_review_required(self) -> bool:
        return bool(self.review_reasons)

    def info(self) -> list[str]:
        """Things the machine cannot judge; shown beside the notes, never counted as a warning."""
        return [c.message for c in self.checks if c.status == INFO]

    @property
    def passed(self) -> bool:
        return all(c.status != FAIL for c in self.checks)

    def notes(self) -> list[str]:
        """Plain sentences for the person reviewing: failures first, then warnings."""
        ordered = [c for c in self.checks if c.status == FAIL] + [c for c in self.checks if c.status == WARN]
        return [c.message for c in ordered]


def sniff(data: bytes) -> tuple[str, int, int]:
    """(mime, width, height) from the file header. Raises ValidationFailed for anything that is not PNG/JPEG/WebP."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return "image/png", width, height
    if data[:2] == b"\xff\xd8":
        return "image/jpeg", *_jpeg_size(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", *_webp_size(data)
    raise ValidationFailed("The service did not return a usable picture.", "unknown image format")


def _jpeg_size(data: bytes) -> tuple[int, int]:
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        i += 2 + length
    raise ValidationFailed("The service did not return a usable picture.", "jpeg size not found")


def _webp_size(data: bytes) -> tuple[int, int]:
    chunk = data[12:16]
    if chunk == b"VP8X" and len(data) >= 30:
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    if chunk == b"VP8L" and len(data) >= 25:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8 " and len(data) >= 30:
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    raise ValidationFailed("The service did not return a usable picture.", "webp size not found")


def facts_of(data: bytes) -> ImageFacts:
    mime, width, height = sniff(data)
    return ImageFacts(mime, width, height, len(data), hashlib.sha256(data).hexdigest())


def parse_hex(value: str) -> tuple[int, int, int] | None:
    text = (value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError:
        return None


def decode_png_pixels(data: bytes, max_pixels: int = MAX_DECODE_PIXELS) -> list[tuple[int, int, int]] | None:
    """RGB pixels of an 8-bit, non-interlaced PNG (colour types 2 and 6), sampled to at most ~20k. None when the file
    is another kind of PNG or too large to decode cheaply: the caller then skips the colour check."""
    try:
        width, height, depth, ctype, _c, _f, interlace = struct.unpack(">IIBBBBB", data[16:29])
        if depth != 8 or ctype not in (2, 6) or interlace or width * height > max_pixels:
            return None
        bpp = 3 if ctype == 2 else 4
        idat, pos = bytearray(), 8
        while pos + 8 <= len(data):
            length, tag = struct.unpack(">I4s", data[pos:pos + 8])
            if tag == b"IDAT":
                idat += data[pos + 8:pos + 8 + length]
            if tag == b"IEND":
                break
            pos += 12 + length
        raw = zlib.decompress(bytes(idat))
        stride = width * bpp
        if len(raw) < (stride + 1) * height:
            return None
        prev = bytearray(stride)
        step = max(1, (width * height) // 20000)
        out, index = [], 0
        for y in range(height):
            base = y * (stride + 1)
            ftype, line = raw[base], bytearray(raw[base + 1:base + 1 + stride])
            _unfilter(ftype, line, prev, bpp)
            for x in range(0, width, 1):
                if index % step == 0:
                    o = x * bpp
                    out.append((line[o], line[o + 1], line[o + 2]))
                index += 1
            prev = line
        return out
    except (struct.error, zlib.error, IndexError, ValueError):
        return None


def _unfilter(ftype: int, line: bytearray, prev: bytearray, bpp: int) -> None:
    if ftype == 0:
        return
    for i in range(len(line)):
        a = line[i - bpp] if i >= bpp else 0
        b = prev[i]
        c = prev[i - bpp] if i >= bpp else 0
        if ftype == 1:
            add = a
        elif ftype == 2:
            add = b
        elif ftype == 3:
            add = (a + b) // 2
        elif ftype == 4:
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            add = a if pa <= pb and pa <= pc else b if pb <= pc else c
        else:
            raise ValueError("bad png filter")
        line[i] = (line[i] + add) & 0xFF


def brand_colour_share(pixels: list[tuple[int, int, int]], colours: list[tuple[int, int, int]]) -> float:
    """Share of sampled pixels within COLOUR_DISTANCE of any brand colour."""
    if not pixels or not colours:
        return 0.0
    near = 0
    limit = COLOUR_DISTANCE ** 2
    for r, g, b in pixels:
        if any((r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2 <= limit for cr, cg, cb in colours):
            near += 1
    return near / len(pixels)


def check_image(data: bytes, requested_aspect: str, known_hashes: frozenset[str] | set[str] = frozenset(),
                brand_colours: list[str] | None = None, logo_required: bool = False,
                min_side: int = MIN_SIDE, *, brief: str = "", known_phashes: frozenset[str] | set[str] = frozenset(),
                recommended_side: int = 0, product_references: int = 0,
                logo_applied: bool = False, logo_stamped: bool = False,
                colour_data: bytes | None = None) -> tuple[ImageFacts | None, QualityReport]:
    """Run every check. ``facts`` is None when the file is not an image at all (a failed report explains).

    Keyword inputs: the brief (to spot requested text), perceptual hashes of earlier pictures (near-duplicates),
    ``recommended_side`` (0 = skip the resolution advice), how many product photographs were used as references, and
    whether the customer's real logo was pasted on (then it is exact, but a person still confirms the placement).
    ``logo_stamped``: the app put the required logo on by itself, at the brand's place and size, so there is nothing a
    person has to find. ``colour_data``: the picture before the logo, so the logo cannot satisfy the colour check."""
    report = QualityReport()
    try:
        facts = facts_of(data)
    except ValidationFailed:
        report.checks.append(Check("format", FAIL, "The service did not return a usable picture. Please try again."))
        return None, report
    report.checks.append(Check("format", PASS, "File type is fine."))
    if facts.size > MAX_BYTES:
        report.checks.append(Check("size", FAIL, "The picture file is too large to use."))
    else:
        report.checks.append(Check("size", PASS, "File size is fine."))
    if min(facts.width, facts.height) < min_side:
        report.checks.append(Check("dimensions", FAIL, "The picture is too small to use."))
    elif max(facts.width, facts.height) > MAX_SIDE:
        report.checks.append(Check("dimensions", FAIL, "The picture is too large to use."))
    else:
        report.checks.append(Check("dimensions", PASS, "Picture size is fine."))
    target = RATIOS.get(requested_aspect)
    if target:
        diff = abs(facts.width / facts.height - target) / target
        if diff > ASPECT_FAIL:
            report.checks.append(Check("aspect_ratio", FAIL, f"The picture shape is far from the {requested_aspect} you asked for."))
        elif diff > ASPECT_WARN:
            report.checks.append(Check("aspect_ratio", WARN, f"The picture is close to, not exactly, the {requested_aspect} shape; it may need fitting."))
        else:
            report.checks.append(Check("aspect_ratio", PASS, "Picture shape matches the request."))
    if facts.sha256 in known_hashes:
        report.checks.append(Check("duplicate", FAIL, "This is an exact copy of a picture you already have."))
    else:
        report.checks.append(Check("duplicate", PASS, "Not a copy of an earlier picture."))
    colours = [c for c in (parse_hex(v) for v in (brand_colours or [])) if c]
    if colours:
        source = colour_data or data
        pixels = decode_png_pixels(source) if source[:4] == b"\x89PNG" else None
        if pixels is None:
            report.checks.append(Check("brand_colours", WARN, "Brand colours could not be measured for this file; please check them by eye."))
        elif brand_colour_share(pixels, colours) >= COLOUR_MIN_SHARE:
            report.checks.append(Check("brand_colours", PASS, "Brand colours appear in the picture."))
        else:
            report.checks.append(Check("brand_colours", WARN, "None of your brand colours stand out in this picture."))
    if recommended_side and max(facts.width, facts.height) < recommended_side:
        report.checks.append(Check("resolution", WARN, f"The picture is smaller than {recommended_side} pixels on its long side and may look soft on screen."))
    elif recommended_side:
        report.checks.append(Check("resolution", PASS, "Resolution is good for social media."))
    report.phash = _phash(data)
    if report.phash and known_phashes:
        from reckon_sales_agent.media.imaging import NEAR_DUPLICATE_BITS, nearest
        if facts.sha256 not in known_hashes and nearest(report.phash, known_phashes) <= NEAR_DUPLICATE_BITS:
            report.checks.append(Check("near_duplicate", WARN, "This looks almost the same as a picture you already have."))
    if brief and TEXT_REQUEST.search(brief):
        report.checks.append(Check("text_rendering", WARN, "The picture may contain words. Image makers often misspell or distort text, so read every word before approving."))
    report.checks.append(Check("prompt_relevance", INFO, "Whether the picture matches your brief is not measured automatically. Please compare it with what you asked for."))
    if logo_required:
        report.checks.append(Check("logo", WARN, "Your brand rules need the logo. Please check the logo by eye before approving."))
    if logo_applied or logo_stamped:
        report.checks.append(Check("logo_integrity", INFO, "Your own logo file was placed on the picture without redrawing it. Please confirm the placement."))
    else:
        report.checks.append(Check("logo_integrity", INFO, "A picture maker can change logo and packaging details. Compare any logo or product with the original."))
    if logo_required or logo_applied:
        report.review_reasons.append("The logo must be correct: please check it against your original.")
    if product_references:
        report.review_reasons.append("Product photographs were used as references. Check that the product and its packaging are unchanged.")
    if any(c.name == "text_rendering" for c in report.checks):
        report.review_reasons.append("The picture may contain text: read every word.")
    if report.review_reasons:
        report.review_reasons.insert(0, HUMAN_REVIEW)
    return facts, report


def _phash(data: bytes) -> str:
    try:
        from reckon_sales_agent.media.imaging import perceptual_hash, pillow_available
    except ImportError:          # pragma: no cover
        return ""
    return perceptual_hash(data) if pillow_available() else ""
