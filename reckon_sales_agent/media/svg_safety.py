"""Make a model-written SVG safe to draw (pure: no Frappe, no SDK, no browser).

The model returns an SVG as text. Before anything draws it we keep only what a flat graphic needs: shapes, paths, text,
gradients and a few soft effects. Anything that can load something (an ``<image>``, a link to another file, a font or
style import), run code (``<script>``, event attributes, ``<foreignObject>``) or blow up the parser (entities, a
DOCTYPE) is refused, not repaired. The answer is either a clean SVG string or a ``SvgRejected`` with a short reason.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

MAX_SVG_BYTES = 400_000
MAX_ELEMENTS = 3000
SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED_TAGS = frozenset({
    "svg", "g", "defs", "title", "desc", "rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "tspan",
    "linearGradient", "radialGradient", "stop", "clipPath", "filter", "feDropShadow", "feGaussianBlur", "feOffset",
    "feFlood", "feComposite", "feMerge", "feMergeNode"})
_BAD_VALUE = re.compile(r"(javascript:|data:|expression\s*\(|@import|url\(\s*['\"]?\s*(?!#)|<\s*script|&\s*#?\w+;)", re.IGNORECASE)
_LOCAL_REF = re.compile(r"^#[A-Za-z_][\w\-.:]*$")
_FUNC_REF = re.compile(r"url\(\s*['\"]?#[A-Za-z_][\w\-.:]*['\"]?\s*\)")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


class SvgRejected(ValueError):
    """The SVG cannot be drawn safely. The message is short and holds no part of the SVG."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _check_value(name: str, value: str) -> None:
    probe = _FUNC_REF.sub("", value)          # url(#gradient) is fine, any other url(...) is not
    if _BAD_VALUE.search(probe):
        raise SvgRejected(f"attribute {name} is not allowed")


def sanitize_svg(text: str, width: int, height: int) -> str:
    """The cleaned SVG as text, sized ``width`` x ``height``. Raises ``SvgRejected``."""
    if not isinstance(text, str) or not text.strip():
        raise SvgRejected("empty drawing")
    if len(text.encode("utf-8")) > MAX_SVG_BYTES:
        raise SvgRejected("drawing too large")
    start = text.find("<svg")
    if start < 0:
        raise SvgRejected("not an SVG")
    text = text[start:text.rfind("</svg>") + 6] if "</svg>" in text else text[start:]
    if re.search(r"<!\s*(DOCTYPE|ENTITY)|<\?xml-stylesheet|<!\[CDATA\[", text, re.IGNORECASE):
        raise SvgRejected("document type or entity not allowed")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise SvgRejected("the drawing is not valid SVG") from None
    if _local(root.tag) != "svg":
        raise SvgRejected("not an SVG")
    count = 0
    for node in root.iter():
        count += 1
        if count > MAX_ELEMENTS:
            raise SvgRejected("too many parts")
        if not isinstance(node.tag, str):
            raise SvgRejected("comments and instructions are not allowed")
        tag = _local(node.tag)
        if tag not in ALLOWED_TAGS:
            raise SvgRejected(f"element <{tag}> is not allowed")
        for key in list(node.attrib):
            name = _local(key)
            value = node.attrib[key]
            low = name.lower()
            if low.startswith("on"):
                raise SvgRejected("event handlers are not allowed")
            if low == "href":
                if not _LOCAL_REF.match(value.strip()):
                    raise SvgRejected("links to other files are not allowed")
                continue
            if "}" in key and not key.startswith("{" + SVG_NS + "}") and low not in ("space", "lang"):
                raise SvgRejected("unknown attribute namespace")
            if low == "style":
                for part in value.split(";"):
                    _check_value("style", part)
                continue
            _check_value(name, value)
        if node.text and tag not in ("text", "tspan", "title", "desc") and node.text.strip():
            raise SvgRejected("stray text")
    root.set("xmlns", SVG_NS)
    for attr in ("width", "height"):
        root.attrib.pop(attr, None)
    root.set("width", str(int(width)))
    root.set("height", str(int(height)))
    view = root.get("viewBox", "").replace(",", " ").split()
    if len(view) != 4 or not all(_NUMBER.match(v) for v in view) or float(view[2]) <= 0 or float(view[3]) <= 0:
        root.set("viewBox", f"0 0 {int(width)} {int(height)}")
    ET.register_namespace("", SVG_NS)
    return ET.tostring(root, encoding="unicode")


def has_bangla(svg: str) -> bool:
    return bool(re.search(r"[ঀ-৿]", svg or ""))
