"""Help Center rendering: Markdown to safe HTML, the allowlist sanitiser, and plain-text helpers. Owner: CA4.

Pure (no Frappe, no network). Written for this app from the design (9.2) and the public HTML/Markdown specifications;
nothing is ported. Two layers, so one mistake cannot become a script in a customer's browser:

1. ``render_markdown`` escapes every character of the source first, so raw HTML typed by an author is shown as text.
   It then adds only the tags it generates itself.
2. ``sanitise_html`` rebuilds the result from an allowlist (tags, attributes, URL schemes), whatever produced it. It is
   also used for HTML that comes from outside (a page imported from a URL, an email).
"""

from __future__ import annotations

import html
import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import urlsplit

ALLOWED_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "p", "br", "hr", "ul", "ol", "li", "blockquote", "pre", "code", "strong", "em", "del",
    "table", "thead", "tbody", "tr", "th", "td", "a", "img",
})
# Content of these elements is dropped with the element (a script's text is not "text").
DROP_WITH_CONTENT = frozenset({
    "script", "style", "iframe", "frame", "frameset", "object", "embed", "applet", "svg", "math", "template",
    "noscript", "title", "textarea", "select", "option", "form", "button", "input", "head", "link", "meta", "base",
    "audio", "video", "source", "track", "canvas", "dialog", "xmp", "plaintext", "noembed", "noframes",
})
VOID = frozenset({"br", "hr", "img"})
LINK_SCHEMES = ("http", "https", "mailto")
MAX_HTML = 400_000
MAX_URL = 2000
_CONTROL = re.compile(r"[\x00-\x20\x7f-\x9f​-‏  ﻿]+")


def clean_url(value: str, *, allow_relative: bool = True) -> str | None:
    """The URL when it is safe to put in a link, else None. Allowed: http, https, mailto, a path on this site, a #fragment."""
    raw = str(value or "")
    if len(raw) > MAX_URL:
        return None
    squeezed = _CONTROL.sub("", raw)          # "java\tscript:" and similar tricks
    if not squeezed:
        return None
    lowered = squeezed.lower()
    if lowered.startswith("//") or "\\" in squeezed:
        return None
    if allow_relative and (lowered.startswith("/") or lowered.startswith("#")):
        return squeezed
    scheme = urlsplit(squeezed).scheme.lower()
    if scheme in LINK_SCHEMES:
        if scheme in ("http", "https") and not urlsplit(squeezed).netloc:
            return None
        return squeezed
    return None


def url_host(value: str) -> str:
    try:
        return (urlsplit(str(value or "")).hostname or "").lower()
    except ValueError:
        return ""


class _Sanitiser(HTMLParser):
    def __init__(self, image_hosts: frozenset[str] | None, link_base_hosts: frozenset[str]):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str | None] = []     # the tag we emitted for each open element, or None when it was dropped
        self.skip_depth = 0
        self.image_hosts = image_hosts
        self.link_base_hosts = link_base_hosts

    # -- helpers
    def _attrs(self, attrs) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, value in attrs:
            key = (key or "").lower()
            if key and key not in out:
                out[key] = value or ""
        return out

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.skip_depth:
            if tag in DROP_WITH_CONTENT and tag not in VOID:
                self.skip_depth += 1
            return
        if tag in DROP_WITH_CONTENT:
            if tag not in ("input", "link", "meta", "base", "source", "track"):
                self.skip_depth = 1
            return
        if tag not in ALLOWED_TAGS:
            if tag not in VOID:
                self.stack.append(None)         # unknown wrapper: keep its text, drop the tag
            return
        a = self._attrs(attrs)
        if tag == "a":
            href = clean_url(a.get("href", ""))
            if href is None:
                self.stack.append(None)
                return
            external = bool(url_host(href)) and url_host(href) not in self.link_base_hosts
            rel = ' rel="noopener nofollow ugc"' if external else ""
            self.out.append(f'<a href="{html.escape(href, quote=True)}"{rel}>')
            self.stack.append("a")
            return
        if tag == "img":
            src = clean_url(a.get("src", ""), allow_relative=False)
            host = url_host(src or "")
            ok = bool(src) and src.lower().startswith("https://") and self.image_hosts is not None \
                and host in self.image_hosts
            alt = a.get("alt", "")[:200]
            if ok:
                self.out.append(f'<img src="{html.escape(src, quote=True)}" alt="{html.escape(alt, quote=True)}" '
                                'loading="lazy" decoding="async">')
            elif alt:
                self.out.append(html.escape(alt))   # a picture we may not show leaves its description
            return
        if tag in ("th", "td"):
            extra = ""
            for name in ("colspan", "rowspan"):
                if a.get(name, "").isdigit() and 1 <= int(a[name]) <= 20:
                    extra += f' {name}="{int(a[name])}"'
            self.out.append(f"<{tag}{extra}>")
        elif tag == "code":
            lang = re.fullmatch(r"language-[a-z0-9_+-]{1,20}", a.get("class", "").strip().lower())
            self.out.append(f'<code class="{lang.group(0)}">' if lang else "<code>")
        else:
            self.out.append(f"<{tag}>")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in VOID or tag in ALLOWED_TAGS and tag in ("br", "hr", "img"):
            self.handle_starttag(tag, attrs)
        elif tag not in DROP_WITH_CONTENT or self.skip_depth:
            return                                # self-closing unknown or dropped: nothing to open or close

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skip_depth:
            if tag in DROP_WITH_CONTENT:
                self.skip_depth -= 1
            return
        if tag in VOID or tag in DROP_WITH_CONTENT:
            return
        # close up to the matching open element; an end tag with no open match is ignored
        for index in range(len(self.stack) - 1, -1, -1):
            opened = self.stack[index]
            if opened == tag or (opened is None and tag not in ALLOWED_TAGS):
                while len(self.stack) > index:
                    emitted = self.stack.pop()
                    if emitted:
                        self.out.append(f"</{emitted}>")
                return

    def handle_data(self, data):
        if not self.skip_depth:
            self.out.append(html.escape(data, quote=False))

    def handle_comment(self, data):
        return

    def handle_decl(self, decl):
        return

    def handle_pi(self, data):
        return

    def unknown_decl(self, data):
        return

    def close_all(self):
        while self.stack:
            emitted = self.stack.pop()
            if emitted:
                self.out.append(f"</{emitted}>")


def sanitise_html(markup: str, image_hosts: set[str] | frozenset[str] | None = None,
                  link_base_hosts: set[str] | frozenset[str] | None = None) -> str:
    """HTML rebuilt from an allowlist. ``image_hosts`` are the https hosts the Company lists for pictures (None or empty:
    no picture is shown). Links to a host outside ``link_base_hosts`` get ``rel="noopener nofollow ugc"``."""
    text = str(markup or "")[:MAX_HTML]
    parser = _Sanitiser(frozenset(h.lower() for h in image_hosts) if image_hosts is not None else None,
                        frozenset(h.lower() for h in (link_base_hosts or ())))
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 - a parser failure must never let the raw text through
        return html.escape(text, quote=False)
    parser.close_all()
    return "".join(parser.out)


# --------------------------------------------------------------------------- Markdown

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)\s*([A-Za-z0-9_+-]{0,20})\s*$")
_UL = re.compile(r"^\s*[-*+]\s+(.*)$")
_OL = re.compile(r"^\s*\d{1,3}[.)]\s+(.*)$")
_QUOTE = re.compile(r"^\s*&gt;\s?(.*)$")
_HR = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;[^)]*&quot;)?\)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;[^)]*&quot;)?\)")
_AUTOLINK = re.compile(r"(?<![\"'=>(])\b(https?://[^\s<)]+[^\s<).,;:!?])")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])|(?<![_\w])_(?!\s)(.+?)(?<!\s)_(?![_\w])")
_STRIKE = re.compile(r"~~(.+?)~~")
_CODE = re.compile(r"`([^`\n]+)`")


def _inline(escaped: str) -> str:
    """Inline syntax on text that is already HTML-escaped."""
    spans: list[str] = []

    def keep(match):
        spans.append(match.group(1))
        return f"\x00{len(spans) - 1}\x00"

    text = _CODE.sub(keep, escaped)
    text = _IMAGE.sub(lambda m: f'<img src="{m.group(2)}" alt="{m.group(1)}">', text)
    text = _LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', text)
    text = _AUTOLINK.sub(lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>', text)
    text = _BOLD.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", text)
    text = _ITALIC.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", text)
    text = _STRIKE.sub(lambda m: f"<del>{m.group(1)}</del>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{spans[int(m.group(1))]}</code>", text)


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def render_markdown(md: str, image_hosts: set[str] | frozenset[str] | None = None,
                    link_base_hosts: set[str] | frozenset[str] | None = None) -> str:
    """Safe HTML for an article body. Raw HTML in the source is shown as text; the result is also run through
    ``sanitise_html`` (pictures only from the hosts the Company lists)."""
    source = unicodedata.normalize("NFC", str(md or "")).replace("\r\n", "\n").replace("\r", "\n")[:MAX_HTML]
    lines = html.escape(source, quote=True).split("\n")
    out: list[str] = []
    i, n = 0, len(lines)

    def paragraph_break(line: str) -> bool:
        return (not line.strip() or bool(_HEADING.match(line) or _FENCE.match(line) or _UL.match(line)
                or _OL.match(line) or _QUOTE.match(line) or _HR.match(line)))

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        fence = _FENCE.match(line)
        if fence:
            lang, body = fence.group(2).lower(), []
            i += 1
            while i < n and not _FENCE.match(lines[i]):
                body.append(lines[i])
                i += 1
            i += 1
            cls = f' class="language-{lang}"' if lang else ""
            out.append(f"<pre><code{cls}>{chr(10).join(body)}</code></pre>")
            continue
        heading = _HEADING.match(line)
        if heading:
            level = min(len(heading.group(1)), 4)
            out.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            i += 1
            continue
        if _HR.match(line):
            out.append("<hr>")
            i += 1
            continue
        if _QUOTE.match(line):
            quote = []
            while i < n and _QUOTE.match(lines[i]):
                quote.append(_QUOTE.match(lines[i]).group(1))
                i += 1
            out.append(f"<blockquote><p>{_inline(' '.join(quote))}</p></blockquote>")
            continue
        if _UL.match(line) or _OL.match(line):
            ordered = bool(_OL.match(line))
            pattern = _OL if ordered else _UL
            items = []
            while i < n and pattern.match(lines[i]):
                items.append(f"<li>{_inline(pattern.match(lines[i]).group(1))}</li>")
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue
        if "|" in line and i + 1 < n and _TABLE_SEP.match(lines[i + 1]) and "|" in lines[i + 1] + line:
            head = _cells(line)
            i += 2
            rows = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_cells(lines[i]))
                i += 1
            thead = "".join(f"<th>{_inline(c)}</th>" for c in head)
            tbody = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>" for row in rows)
            out.append(f"<table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table>")
            continue
        para = [line.strip()]
        i += 1
        while i < n and not paragraph_break(lines[i]):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_inline('<br>'.join(para))}</p>")
    return sanitise_html("\n".join(out), image_hosts, link_base_hosts)


# --------------------------------------------------------------------------- plain text and snippets

class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT and tag not in VOID:
            self.skip += 1
        elif tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr", "blockquote", "pre", "hr", "div"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT and self.skip:
            self.skip -= 1
        elif tag in ("p", "li", "h1", "h2", "h3", "h4", "tr", "td", "th"):
            self.parts.append(" \n" if tag != "td" and tag != "th" else " ")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    """The words of an HTML fragment (no tags, no script text), with line breaks kept between blocks."""
    parser = _Text()
    try:
        parser.feed(str(markup or "")[:MAX_HTML])
        parser.close()
    except Exception:  # noqa: BLE001
        return ""
    text = "".join(parser.parts)
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def markdown_to_text(md: str) -> str:
    """Plain words of a Markdown source (used for the search index and the assistant's chunks)."""
    return html_to_text(render_markdown(md, image_hosts=None))


def split_sections(md: str) -> list[tuple[str | None, str]]:
    """(heading, text) pairs from a Markdown source, one per heading, for heading-aware chunking."""
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    in_fence = False
    for line in unicodedata.normalize("NFC", str(md or "")).replace("\r\n", "\n").split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else _HEADING.match(html.escape(line, quote=True))
        if heading:
            sections.append((html.unescape(re.sub(r"[*_`]", "", heading.group(2))).strip()[:140], []))
        else:
            sections[-1][1].append(line)
    out = []
    for heading, body in sections:
        text = markdown_to_text("\n".join(body))
        if text.strip():
            out.append((heading, text))
    return out


def snippet(text: str, query_tokens: list[str], length: int = 180) -> str:
    """HTML-escaped excerpt around the first match with the matches wrapped in <mark>. Safe to put in a page."""
    plain = " ".join(str(text or "").split())
    if not plain:
        return ""
    lowered = plain.casefold()
    first = -1
    for token in query_tokens:
        pos = lowered.find(token.casefold())
        if pos != -1 and (first == -1 or pos < first):
            first = pos
    start = max(0, first - length // 3) if first > 0 else 0
    piece = plain[start:start + length]
    escaped = html.escape(piece, quote=False)
    tokens = sorted({html.escape(t, quote=False) for t in query_tokens if t}, key=len, reverse=True)
    if tokens:   # one pass, so a word like "mark" is never matched inside a tag we just added
        escaped = re.sub("|".join(re.escape(t) for t in tokens), lambda m: f"<mark>{m.group(0)}</mark>", escaped,
                         flags=re.IGNORECASE)
    prefix = "… " if start > 0 else ""
    suffix = " …" if start + length < len(plain) else ""
    return prefix + escaped + suffix
