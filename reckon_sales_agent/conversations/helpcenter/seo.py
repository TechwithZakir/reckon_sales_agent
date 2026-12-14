"""SEO data for public help pages: title, description, canonical, hreflang, Open Graph, JSON-LD, sitemap, robots. Owner: CA4.

Pure functions. Every value that came from an author is escaped by the template (Jinja autoescape) or by ``json_ld``
below; nothing here builds markup from text.
"""

from __future__ import annotations

import html
import json
from datetime import date, datetime
from urllib.parse import quote

MAX_TITLE = 70
MAX_DESCRIPTION = 160
LOCALE_NAMES = {"en": "English", "bn": "বাংলা"}


def clip(text: str, limit: int) -> str:
    plain = " ".join(str(text or "").split())
    if len(plain) <= limit:
        return plain
    cut = plain[: limit - 1].rsplit(" ", 1)[0] or plain[: limit - 1]
    return cut.rstrip(" ,.;:-") + "…"


def path_for(portal: str, locale: str | None = None, kind: str = "home", slug: str | None = None) -> str:
    """The site path of a page. Slugs are percent-encoded so Bangla slugs are valid URLs."""
    base = f"/help/{quote(portal, safe='')}"
    if locale:
        base += f"/{quote(locale, safe='')}"
    if kind == "home":
        return base
    if kind in ("category", "article"):
        return f"{base}/{'c' if kind == 'category' else 'a'}/{quote(slug or '', safe='')}"
    if kind == "search":
        return f"{base}/search"
    raise ValueError(f"unknown page kind {kind}")


def absolute(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + path


def json_ld(data: dict) -> str:
    """JSON for a ``<script type="application/ld+json">`` block that cannot close the script early."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028")


def iso(value) -> str | None:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value) if value else None


def article_json_ld(url: str, title: str, description: str, published, modified, site_name: str, locale: str) -> str:
    return json_ld({"@context": "https://schema.org", "@type": "Article", "headline": clip(title, 110),
                    "description": clip(description, MAX_DESCRIPTION), "inLanguage": locale, "mainEntityOfPage": url,
                    "datePublished": iso(published), "dateModified": iso(modified or published),
                    "publisher": {"@type": "Organization", "name": site_name}})


def faq_json_ld(question: str, answer_text: str) -> str:
    return json_ld({"@context": "https://schema.org", "@type": "FAQPage",
                    "mainEntity": [{"@type": "Question", "name": clip(question, 300),
                                    "acceptedAnswer": {"@type": "Answer", "text": clip(answer_text, 1500)}}]})


def page_meta(*, base_url: str, portal: str, locale: str, kind: str, title: str, description: str, slug: str | None = None,
              site_name: str = "", noindex: bool = False, translations: dict | None = None, published=None,
              modified=None, faq_text: str | None = None) -> dict:
    """Everything the page template puts in ``<head>``. ``translations`` maps locale to slug of the same article (or of
    the portal home when ``kind`` is home)."""
    canonical = absolute(base_url, path_for(portal, locale, kind, slug))
    alternates = []
    for code, other_slug in sorted((translations or {}).items()):
        alternates.append({"hreflang": code, "href": absolute(base_url, path_for(portal, code, kind, other_slug))})
    if len(alternates) > 1:
        default = next((a for a in alternates if a["hreflang"] == "en"), alternates[0])
        alternates.append({"hreflang": "x-default", "href": default["href"]})
    full_title = clip(title, MAX_TITLE) + (f" | {clip(site_name, 40)}" if site_name and kind != "home" else "")
    meta = {
        "title": full_title,
        "description": clip(description, MAX_DESCRIPTION),
        "canonical": canonical,
        "robots": "noindex, nofollow" if noindex else "index, follow",
        "alternates": alternates,
        "og": {"og:title": clip(title, MAX_TITLE), "og:description": clip(description, MAX_DESCRIPTION),
               "og:type": "article" if kind == "article" else "website", "og:url": canonical,
               "og:site_name": clip(site_name, 60), "og:locale": locale},
        "json_ld": [],
    }
    if kind == "article" and not noindex:
        meta["json_ld"].append(article_json_ld(canonical, title, description, published, modified, site_name, locale))
        if faq_text:
            meta["json_ld"].append(faq_json_ld(title, faq_text))
    return meta


def sitemap_xml(base_url: str, portal: str, entries: list[dict]) -> str:
    """``entries``: {locale, kind, slug, modified}. Only published pages are passed in by the caller."""
    rows = []
    for e in entries[:50000]:
        loc = absolute(base_url, path_for(portal, e["locale"], e["kind"], e.get("slug")))
        last = iso(e.get("modified"))
        rows.append(f"<url><loc>{html.escape(loc, quote=True)}</loc>"
                    + (f"<lastmod>{html.escape(last[:10])}</lastmod>" if last else "") + "</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(rows) + "</urlset>")


def robots_txt(base_url: str, portal: str, hide_from_search_engines: bool) -> str:
    if hide_from_search_engines:
        return "User-agent: *\nDisallow: /\n"
    sitemap = absolute(base_url, f"/api/method/reckon_sales_agent.api_help_public.sitemap?portal={quote(portal, safe='')}")
    return f"User-agent: *\nAllow: /help/{quote(portal, safe='')}\nSitemap: {sitemap}\n"
