"""Help portals: path parsing, portal lookup, published reads for the public pages. Owner: CA4.

The Company of a public page is always read from the portal record found by its slug on the server. A visitor never
sends a Company. Everything public reads only ``Published`` articles of a ``published`` portal of a Company with an
active subscription, and answers "not found" (never "forbidden") for anything else, so a page cannot be told apart from
one that does not exist.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from reckon_sales_agent.conversations.types import ArticlePublic, PortalRef

LOCALES = ("en", "bn")
PORTAL_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38})[a-z0-9]$")
# Slugs that would collide with a route word, a platform path or a locale. Refused when a portal is saved.
RESERVED_SLUGS = frozenset({
    "help", "admin", "api", "app", "assets", "files", "static", "www", "c", "a", "en", "bn", "search", "sitemap",
    "robots", "index", "portal", "category", "article", "articles", "login", "logout", "signup", "chat", "rate", "l", "f",
    "support", "docs", "status", "health", "me", "new", "edit", "preview", "feedback", "cdn", "mail", "ftp", "test",
    "reckon", "platform", "desk", "private", "public", "update", "method", "all",
})


class _Segment:
    """One path segment: letters of any script (with their combining marks), digits, dash, underscore, dot. 1 to 200 chars."""

    @staticmethod
    def match(text: str) -> bool:
        return 1 <= len(text) <= 200 and all(c.isalnum() or c in "-_." or unicodedata.category(c).startswith("M")
                                             or c in "\u200c\u200d" for c in text)


SEGMENT = _Segment()
MAX_SEGMENTS = 4


@dataclass(frozen=True)
class Route:
    kind: str            # home, category, article, search, sitemap, robots, notfound
    locale: str | None   # None when the address named no locale (the portal default applies)
    slug: str | None = None


NOT_FOUND = Route("notfound", None)


def valid_portal_slug(slug: str) -> bool:
    text = str(slug or "")
    return bool(PORTAL_SLUG.match(text)) and "--" not in text and text not in RESERVED_SLUGS


def parse_route(rest: str | None, locales: tuple[str, ...] = LOCALES) -> Route:
    """What a path after ``/help/<portal>`` asks for. Pure. Anything odd is ``notfound``."""
    segments = [s for s in str(rest or "").split("/") if s != ""]
    if len(segments) > MAX_SEGMENTS or any(not SEGMENT.match(s) or s in (".", "..") for s in segments):
        return NOT_FOUND
    locale = None
    if segments and segments[0] in LOCALES:
        if segments[0] not in locales:
            return NOT_FOUND
        locale = segments.pop(0)
    if not segments:
        return Route("home", locale)
    head = segments[0]
    if len(segments) == 2 and head in ("c", "a"):
        return Route("category" if head == "c" else "article", locale, segments[1])
    if len(segments) == 1 and head == "search":
        return Route("search", locale)
    if len(segments) == 1 and head == "sitemap.xml":
        return Route("sitemap", locale)
    if len(segments) == 1 and head == "robots.txt":
        return Route("robots", locale)
    return NOT_FOUND


def path_portal_slug(path: str) -> str | None:
    """The portal slug in ``/help/<slug>/...``, or None."""
    parts = [p for p in str(path or "").split("/") if p]
    if len(parts) >= 2 and parts[0] == "help":
        return parts[1]
    return None


def resolve_portal_with(lookup: Callable[[str, str], PortalRef | None], host: str, path: str) -> PortalRef | None:
    """Pure over a lookup callable ``lookup(kind, value)`` where kind is ``slug`` or ``domain``. V1 resolves by path
    slug; a custom domain is looked up only when the host is not one of ours and a portal claims it."""
    slug = path_portal_slug(path)
    if slug is not None:
        if slug in RESERVED_SLUGS or not PORTAL_SLUG.match(slug):
            return None
        return lookup("slug", slug)
    domain = str(host or "").split(":")[0].lower()
    return lookup("domain", domain) if domain else None


def _row_to_ref(row: dict, locales: list[str]) -> PortalRef:
    default = row.get("default_locale") or "en"
    all_locales = tuple(dict.fromkeys([default, *[x for x in locales if x in LOCALES]]))
    return PortalRef(name=row["name"], company=row["company"], slug=row["slug"], default_locale=default,
                     locales=all_locales, hide_from_search_engines=bool(row.get("hide_from_search_engines")))


def _entitled(company: str) -> bool:
    import frappe

    key = f"rsa_help_entitled:{company}"
    cached = frappe.cache.get_value(key)
    if cached is not None:
        return cached == "1"
    try:
        from reckon_sales_agent.usage import assert_entitled

        assert_entitled(company)
        ok = True
    except Exception:  # noqa: BLE001 - not subscribed, disabled or the platform check failed: closed
        ok = False
    frappe.cache.set_value(key, "1" if ok else "0", expires_in_sec=60)
    return ok


def _db_lookup(kind: str, value: str) -> PortalRef | None:
    import frappe

    filters = {"slug": value, "published": 1} if kind == "slug" else {"custom_domain": value, "published": 1}
    if kind == "domain" and not value:
        return None
    rows = frappe.get_all("Help Portal", filters=filters,
                          fields=["name", "company", "slug", "default_locale", "hide_from_search_engines"], limit=2)
    if len(rows) != 1 or not _entitled(rows[0]["company"]):
        return None
    locales = frappe.get_all("Help Portal Locale", filters={"parent": rows[0]["name"], "parenttype": "Help Portal"},
                             pluck="locale", order_by="idx asc")
    return _row_to_ref(rows[0], locales)


def resolve_portal(host: str, path: str) -> PortalRef | None:
    """The published portal a request is for, or None (unknown, unpublished, reserved, or no subscription)."""
    return resolve_portal_with(_db_lookup, host, path)


# --------------------------------------------------------------------------- published reads

def _article_row(portal: str, locale: str, slug: str) -> dict | None:
    import frappe

    rows = frappe.get_all(
        "Help Article", filters={"portal": portal, "locale": locale, "slug": slug, "status": "Published"},
        fields=["name", "portal", "locale", "slug", "title", "summary", "body_html", "category", "published_at",
                "modified", "translation_group", "is_faq", "noindex", "seo_title"], limit=1)
    return rows[0] if rows else None


def public_article(portal: str, locale: str, slug: str) -> ArticlePublic | None:
    """A published article by portal, locale and slug, or None."""
    import frappe

    row = _article_row(portal, locale, slug)
    if not row:
        return None
    translations = {}
    if row.get("translation_group"):
        for other in frappe.get_all("Help Article", filters={"portal": portal, "status": "Published",
                                                             "translation_group": row["translation_group"]},
                                    fields=["locale", "slug"], limit=10):
            translations[other["locale"]] = other["slug"]
    return ArticlePublic(name=row["name"], portal=portal, locale=locale, slug=row["slug"], title=row["title"],
                         summary=row.get("summary") or "", body_html=row.get("body_html") or "",
                         category=row.get("category"), published_at=row.get("published_at"),
                         translations=translations or {locale: row["slug"]})


def redirect_target(portal: str, locale: str, slug: str) -> str | None:
    """The current slug of a published article that once had ``slug`` (a 301), else None."""
    import frappe

    rows = frappe.get_all("Help Article",
                          filters={"portal": portal, "locale": locale, "status": "Published",
                                   "slug_history_json": ["like", f"%{json.dumps(slug, ensure_ascii=False)[1:-1]}%"]},
                          fields=["slug", "slug_history_json"], limit=20)
    for row in rows:
        if slug in history_of(row.get("slug_history_json")):
            return row["slug"]
    return None


def history_of(raw: str | None) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    return [s for s in data if isinstance(s, str)] if isinstance(data, list) else []


def portal_titles(portal: str, locale: str) -> dict:
    """Title and tagline for a locale of a portal, falling back to the portal title."""
    import frappe

    base = frappe.db.get_value("Help Portal", portal, ["title", "contact_url", "colour", "show_chat_widget_inbox"],
                               as_dict=True) or {}
    row = frappe.get_all("Help Portal Locale", filters={"parent": portal, "parenttype": "Help Portal", "locale": locale},
                         fields=["title", "tagline"], limit=1)
    return {"title": (row[0]["title"] if row and row[0]["title"] else base.get("title")) or "",
            "tagline": (row[0]["tagline"] if row else "") or "", "contact_url": base.get("contact_url") or "",
            "colour": base.get("colour") or "blue", "chat_inbox": base.get("show_chat_widget_inbox")}


def list_categories(portal: str, locale: str) -> list[dict]:
    import frappe

    rows = frappe.get_all("Help Category", filters={"portal": portal, "locale": locale},
                          fields=["name", "title", "slug", "description", "position", "parent_category"],
                          order_by="position asc, title asc", limit=200)
    counts: dict[str, int] = {}
    for r in frappe.get_all("Help Article", filters={"portal": portal, "locale": locale, "status": "Published"},
                            fields=["category"], limit=5000):
        if r["category"]:
            counts[r["category"]] = counts.get(r["category"], 0) + 1
    return [{**r, "count": counts.get(r["name"], 0)} for r in rows]


def list_articles(portal: str, locale: str, category: str | None = None, limit: int = 100) -> list[dict]:
    import frappe

    filters = {"portal": portal, "locale": locale, "status": "Published"}
    if category:
        filters["category"] = category
    return frappe.get_all("Help Article", filters=filters, fields=["name", "title", "slug", "summary", "category"],
                          order_by="position asc, title asc", limit=max(1, min(limit, 200)))


def related_articles(portal: str, locale: str, article: str, category: str | None, limit: int = 4) -> list[dict]:
    """Other published articles of the same category (the editor's order), never the article itself."""
    if not category:
        return []
    return [a for a in list_articles(portal, locale, category, limit + 1) if a["name"] != article][:limit]


def count_view(article: str, visitor_key: str) -> None:
    """One view per visitor per article per hour; never raises."""
    import frappe

    try:
        key = f"rsa_help_view:{article}:{visitor_key}"
        if frappe.cache.get_value(key):
            return
        frappe.cache.set_value(key, "1", expires_in_sec=3600)
        table = frappe.qb.DocType("Help Article")
        frappe.qb.update(table).set(table.view_count, table.view_count + 1).where(table.name == article).run()
    except Exception:  # noqa: BLE001
        return


def sitemap_entries(ref: PortalRef) -> list[dict]:
    """Every public page of a portal for the sitemap: the home page per language and each published article."""
    import frappe

    entries = [{"locale": loc, "kind": "home", "slug": None, "modified": None} for loc in ref.locales]
    rows = frappe.get_all("Help Article", filters={"portal": ref.name, "status": "Published", "noindex": 0},
                          fields=["locale", "slug", "modified"], order_by="modified desc", limit=5000)
    entries += [{"locale": r["locale"], "kind": "article", "slug": r["slug"], "modified": r["modified"]} for r in rows]
    return entries
