"""Read a public web page for the repurposer, safely (pure: the fetcher is passed in).

All the network safety lives in ``research/url_safety.fetch``: http(s) only, public addresses only (loopback, private,
link-local, metadata and reserved ranges refused), the connection goes to the address that was checked, every redirect
is checked again, and size, time and redirect count are capped. Here the caps are tighter than the research agent's,
and the page is turned into plain text by ``research/parser`` (scripts, styles and forms dropped). The text is passed to
the model only as quoted data.
"""

from __future__ import annotations

from reckon_sales_agent.content_studio.ai.types import BadRequest
from reckon_sales_agent.research.parser import parse_html
from reckon_sales_agent.research.url_safety import FetchError, UnsafeURL, fetch

USER_AGENT = "ReckonContentAgent/1.0"
MAX_BYTES = 600_000
TIMEOUT = 8.0
MAX_REDIRECTS = 3
MAX_CHARS = 12000


def fetch_page_text(url: str, fetcher=fetch) -> tuple[str, str]:
    """(title, text) of a public page. Plain-language ``BadRequest`` for anything unsafe or unreadable."""
    url = (url or "").strip()
    if not url or len(url) > 2000:
        raise BadRequest("Paste the web address of a public page.")
    if "://" not in url:
        url = "https://" + url
    try:
        result = fetcher(url, user_agent=USER_AGENT, timeout=TIMEOUT, max_bytes=MAX_BYTES, max_redirects=MAX_REDIRECTS)
    except UnsafeURL:
        raise BadRequest("That address cannot be used. Use the public web address of a page (starting with http or https).") from None
    except FetchError:
        raise BadRequest("The page could not be read. Check the address, or paste the text instead.") from None
    page = parse_html(result.text, result.url)
    text = " ".join((page.text or "").split())[:MAX_CHARS]
    if len(text) < 40:
        raise BadRequest("There was not enough readable text on that page. Paste the text instead.")
    return (page.title or "")[:150], text
