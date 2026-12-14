"""Bring text into the Help Center: a web page (through the safe fetcher) or pasted text becomes Markdown. Owner: CA4.

Pure conversion (``html_to_markdown``, ``text_to_markdown``) plus one network function that only ever goes through
``research.url_safety.fetch`` (public addresses only, every redirect re-checked, size and time limited). Whatever a
page says is data: the result is Markdown that the normal renderer escapes and sanitises when the article is saved.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

from reckon_sales_agent.conversations.helpcenter.render import clean_url

MAX_IMPORT_CHARS = 100_000
SKIP = frozenset({"script", "style", "noscript", "template", "svg", "iframe", "form", "nav", "footer", "aside",
                  "header", "button", "select", "textarea", "head"})
BLOCK_BREAK = frozenset({"p", "div", "section", "article", "main", "tr", "br", "li", "ul", "ol", "table", "blockquote",
                         "pre", "h1", "h2", "h3", "h4", "h5", "h6"})


class _ToMarkdown(HTMLParser):
    def __init__(self, base_url: str | None):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self.in_title = False
        self.href: list[str | None] = []
        self.list_stack: list[list] = []     # ["ul"|"ol", counter]
        self.in_pre = False
        self.in_cell = False
        self.main_depth = 0
        self.main_parts: list[str] | None = None

    def _w(self, text: str) -> None:
        self.out.append(text)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs if k}
        if tag == "title":
            self.in_title = True
            return
        if tag in SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._w("\n\n" + "#" * min(int(tag[1]) + (0 if tag != "h1" else 0), 4) + " ")
        elif tag in ("p", "div", "section", "article", "main", "blockquote"):
            self._w("\n\n" + ("> " if tag == "blockquote" else ""))
        elif tag == "br":
            self._w("  \n")
        elif tag in ("ul", "ol"):
            self.list_stack.append([tag, 0])
            self._w("\n")
        elif tag == "li":
            if self.list_stack:
                top = self.list_stack[-1]
                top[1] += 1
                self._w("\n" + ("1. " if top[0] == "ol" else "- "))
            else:
                self._w("\n- ")
        elif tag in ("strong", "b"):
            self._w("**")
        elif tag in ("em", "i"):
            self._w("*")
        elif tag == "code" and not self.in_pre:
            self._w("`")
        elif tag == "pre":
            self.in_pre = True
            self._w("\n\n```\n")
        elif tag == "a":
            href = clean_url(urljoin(self.base, a.get("href", "")) if self.base else a.get("href", ""))
            self.href.append(href)
            self._w("[" if href else "")
        elif tag == "tr":
            self._w("\n| ")
        elif tag in ("td", "th"):
            self.in_cell = True
        elif tag == "hr":
            self._w("\n\n---\n\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            return
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "article", "main", "blockquote"):
            self._w("\n\n")
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self._w("\n")
        elif tag in ("strong", "b"):
            self._w("**")
        elif tag in ("em", "i"):
            self._w("*")
        elif tag == "code" and not self.in_pre:
            self._w("`")
        elif tag == "pre":
            self.in_pre = False
            self._w("\n```\n\n")
        elif tag == "a" and self.href:
            href = self.href.pop()
            if href:
                self._w(f"]({href})")
        elif tag in ("td", "th"):
            self._w(" | ")
            self.in_cell = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
            return
        if self.skip:
            return
        if self.in_pre:
            self._w(data)
            return
        text = re.sub(r"\s+", " ", data)
        if text.strip() or self.out and not self.out[-1].endswith(("\n", " ")):
            self._w(text.replace("|", "\\|") if self.in_cell else text)


def html_to_markdown(markup: str, base_url: str | None = None) -> tuple[str, str]:
    """(title, markdown) from a web page. Navigation, forms, scripts and footers are dropped; links keep only http,
    https, mailto and site paths. The result is Markdown, never HTML."""
    parser = _ToMarkdown(base_url)
    try:
        parser.feed(str(markup or "")[:2_000_000])
        parser.close()
    except Exception:  # noqa: BLE001
        pass
    text = "".join(parser.out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return html.unescape(parser.title).strip()[:140], text[:MAX_IMPORT_CHARS]


def text_to_markdown(text: str) -> tuple[str, str]:
    """Pasted text. Markdown stays as it is; text that looks like a web page is converted. Returns (title, markdown)."""
    raw = str(text or "")[:2_000_000]
    if re.search(r"<(html|body|p|div|h[1-6]|ul|ol|table|article|main)\b", raw, re.I):
        return html_to_markdown(raw)
    body = raw.replace("\r\n", "\n").strip()[:MAX_IMPORT_CHARS]
    first = next((ln.strip().lstrip("# ").strip() for ln in body.splitlines() if ln.strip()), "")
    return first[:140], body


def fetch_page(url: str) -> tuple[str, str]:
    """Read a public web page and convert it. Raises ``ValueError`` with a plain message for an address we will not open
    (not public, not http or https) or a page that cannot be read."""
    from reckon_sales_agent.research.url_safety import FetchError, UnsafeURL, fetch
    from reckon_sales_agent.usage import platform_settings

    platform = platform_settings()
    try:
        result = fetch(url, user_agent=platform.user_agent or "ReckonSalesAgent/1.0", timeout=platform.fetch_timeout or 10,
                       max_bytes=(platform.max_page_kb or 1024) * 1024)
    except UnsafeURL:
        raise ValueError("That address cannot be used. Use the public address of a web page (https://...).") from None
    except FetchError:
        raise ValueError("That page could not be read. Check the address and try again.") from None
    title, markdown = html_to_markdown(result.text, result.url)
    if not markdown.strip():
        raise ValueError("No readable text was found on that page.")
    return title, markdown
