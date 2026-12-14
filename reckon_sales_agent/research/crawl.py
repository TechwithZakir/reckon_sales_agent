"""Fetch a prospect's public pages politely (pure: no Frappe imports).

Every URL is checked against robots.txt, requests to one site are paced, and fetched pages are cached for a
short time. The caller supplies hooks for its own limits (monthly research allowance) so this stays testable.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from reckon_sales_agent.research.parser import ParsedPage, parse_html
from reckon_sales_agent.research.politeness import Politeness, ResponseCache
from reckon_sales_agent.research.url_safety import FetchError, UnsafeURL, fetch


@dataclass
class CrawlResult:
    pages: list[ParsedPage] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    home_state: str = "ok"  # ok | disallowed | unavailable: what robots.txt allowed for the home page


def crawl_site(home: str, *, politeness: Politeness, max_pages: int = 4, fetcher=fetch,
               cache: ResponseCache | None = None, default_country: str = "880",
               may_fetch: Callable[[], str | None] | None = None, on_fetched: Callable[[], None] | None = None,
               **limits) -> CrawlResult:
    """Read the home page, then its about/contact-style links, up to ``max_pages``.

    ``may_fetch()`` returns a reason to stop (for example the monthly limit) or None; ``on_fetched()`` is called
    after each real network fetch (not a cache hit) so the caller can count usage. ``limits`` go to the fetcher
    (``user_agent``, ``timeout``, ``max_bytes``).
    """
    out = CrawlResult()
    out.home_state = politeness.check(home)
    if out.home_state != "ok":
        if out.home_state == "unavailable":
            out.errors.append("robots.txt could not be read right now (site error or timeout); try again later.")
        return out
    queue, seen = [home], set()
    while queue and len(out.pages) < max_pages:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        state = politeness.check(url)
        if state == "disallowed":
            out.errors.append(f"{url}: robots.txt disallows this page")
            continue
        if state == "unavailable":
            out.errors.append(f"{url}: robots.txt could not be read right now")
            continue
        result = cache.get(url) if cache else None
        if result is None:
            stop = may_fetch() if may_fetch else None
            if stop:
                out.errors.append(stop)
                break
            politeness.wait(url)
            try:
                result = fetcher(url, **limits)
            except (UnsafeURL, FetchError) as exc:
                out.errors.append(f"{url}: {exc}")
                continue
            if on_fetched:
                on_fetched()
            if urlsplit(result.url).netloc.lower() != urlsplit(url).netloc.lower() \
                    and politeness.check(result.url) != "ok":
                out.errors.append(f"{url}: redirected to a page robots.txt does not allow")
                continue
            if cache:
                cache.put(url, result)
        page = parse_html(result.text, result.url, default_country)
        out.pages.append(page)
        if len(out.pages) == 1:
            queue.extend(link for link in page.internal_links if link not in seen)
    return out
