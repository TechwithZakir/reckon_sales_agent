"""Polite crawling rules shared by research and the directory crawler (pure: no Frappe imports).

* ``robots.txt`` is checked for every URL, per origin (RFC 9309): a missing file (4xx) means no rules; a server
  error, timeout or connection failure means "assume disallowed for now" (fail closed); an unsafe address means no.
* ``Crawl-delay`` is honoured and there is always a pause between two requests to the same site.
* A small response cache stops "research again" or a retried job from refetching the same page within minutes.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from reckon_sales_agent.research.url_safety import FetchError, FetchResult, UnsafeURL, fetch

MIN_DELAY = 1.0
MAX_DELAY = 30.0  # a site asking for more is not worth waiting for inside one job
ROBOTS_MAX_BYTES = 256 * 1024


@dataclass
class RobotsRules:
    parser: RobotFileParser | None  # None: no rules apply
    available: bool = True  # False: robots.txt could not be read right now (fail closed)
    crawl_delay: float = 0.0


class Politeness:
    """Per-run robots.txt cache and request pacing for one user agent."""

    def __init__(self, user_agent: str, *, fetcher=fetch, sleep=time.sleep, clock=time.monotonic,
                 timeout: float = 10.0, min_delay: float = MIN_DELAY):
        self.user_agent = user_agent
        self.fetcher = fetcher
        self.sleep = sleep
        self.clock = clock
        self.timeout = timeout
        self.min_delay = max(float(min_delay or 0), 0.0)
        self._rules: dict[str, RobotsRules] = {}
        self._last: dict[str, float] = {}

    @staticmethod
    def _origin(url: str) -> tuple[str, str]:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}".lower(), parts.netloc.lower()

    def rules(self, url: str) -> RobotsRules:
        origin, _ = self._origin(url)
        if origin not in self._rules:
            parts = urlsplit(url)
            robots_url = urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))
            try:
                result = self.fetcher(robots_url, user_agent=self.user_agent, timeout=self.timeout,
                                      max_bytes=ROBOTS_MAX_BYTES)
            except UnsafeURL:
                self._rules[origin] = RobotsRules(None, available=False)
            except FetchError as exc:
                # 4xx (not found, forbidden...): no rules. 5xx, 429, timeout, connection failure: not now.
                self._rules[origin] = RobotsRules(None, available=not exc.transient)
            else:
                parser = RobotFileParser()
                parser.parse(result.text.splitlines())
                delay = parser.crawl_delay(self.user_agent) or parser.crawl_delay("*") or 0
                self._rules[origin] = RobotsRules(parser, True, min(max(float(delay), 0.0), MAX_DELAY))
        return self._rules[origin]

    def check(self, url: str) -> str:
        """'ok', 'disallowed' (robots.txt says no) or 'unavailable' (robots.txt could not be read: try later)."""
        rules = self.rules(url)
        if not rules.available:
            return "unavailable"
        if rules.parser is not None and not rules.parser.can_fetch(self.user_agent, url):
            return "disallowed"
        return "ok"

    def wait(self, url: str) -> None:
        """Pause so two requests to one site are at least max(min_delay, Crawl-delay) apart."""
        _, host = self._origin(url)
        gap = max(self.min_delay, self._rules.get(self._origin(url)[0], RobotsRules(None)).crawl_delay)
        last = self._last.get(host)
        if last is not None:
            pause = gap - (self.clock() - last)
            if pause > 0:
                self.sleep(pause)
        self._last[host] = self.clock()


def robots_allow(url: str, user_agent: str, limits: dict | None = None, *, fetcher=fetch) -> bool:
    """One-off robots.txt check for a single URL. Fails closed: a robots.txt that cannot be read right now means no."""
    timeout = float((limits or {}).get("timeout") or 10)
    return Politeness(user_agent, fetcher=fetcher, timeout=timeout).check(url) == "ok"


class ResponseCache:
    """Short-lived page cache. ``store`` is any object with ``get(key)`` and ``set(key, value, ttl)``
    (a Frappe cache adapter in production, a dict wrapper in tests). Keys are hashes of the URL."""

    def __init__(self, store, ttl: int = 3600):
        self.store = store
        self.ttl = ttl

    @staticmethod
    def key(url: str) -> str:
        return "rsa_page:" + hashlib.sha256(url.encode("utf-8")).hexdigest()

    def get(self, url: str) -> FetchResult | None:
        try:
            hit = self.store.get(self.key(url))
        except Exception:  # a cache outage must never stop research
            return None
        if not isinstance(hit, dict) or not isinstance(hit.get("text"), str):
            return None
        return FetchResult(hit.get("url") or url, 200, hit.get("content_type") or "text/html", hit["text"],
                           bool(hit.get("truncated")))

    def put(self, url: str, result: FetchResult) -> None:
        try:
            self.store.set(self.key(url), {"url": result.url, "content_type": result.content_type,
                                           "text": result.text, "truncated": result.truncated}, self.ttl)
        except Exception:
            pass
