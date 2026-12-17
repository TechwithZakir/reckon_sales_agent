"""Public Help Center (CA4): /help/<portal>[/<language>][/c/<category>|/a/<article>|/search|/sitemap.xml|/robots.txt].

Nothing here trusts the browser: the portal comes from the address and must be published and entitled, every read is
filtered by that portal, and unknown, unpublished or other-Company pages are one and the same plain "not found". Article
HTML is sanitised again here before it is shown. The page is never cached by Frappe (one route serves many portals); the
headers below let the browser and any CDN cache it for a short time.
"""

import re

import frappe

no_cache = 1
sitemap = 0

DEFAULT_ACCENT = "#2563eb"
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
# Lists and the home page may be kept for a minute. An article page (or a missing one) is always re-checked with the server,
# so an article that was archived or unpublished is gone for the next visitor and never lingers in a browser or CDN.
CACHE_LISTS = "public, max-age=60"
CACHE_ARTICLE = "no-cache"


def cache_control(kind: str, missing: bool = False) -> str:
    return CACHE_ARTICLE if missing or kind in ("article", "notfound") else CACHE_LISTS


def _accent(colour: str) -> str:
    return colour if HEX.match(colour or "") else DEFAULT_ACCENT


def _headers(noindex: bool, image_hosts: set[str], cache: str = CACHE_ARTICLE) -> dict:
    img = " ".join(["'self'", "data:", *sorted(f"https://{h}" for h in image_hosts)])
    csp = (f"default-src 'self'; img-src {img}; style-src 'self' 'unsafe-inline'; script-src 'self'; "
           "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'")
    headers = {"Cache-Control": cache, "Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff",
               "Referrer-Policy": "strict-origin-when-cross-origin"}
    if noindex:
        headers["X-Robots-Tag"] = "noindex, nofollow"
    return headers


def _redirect(target: str, permanent: bool = True):
    frappe.local.flags.redirect_location = target
    if permanent:
        frappe.local.response["http_status_code"] = 301
    raise frappe.Redirect


def _date(value):
    try:
        return value.strftime("%d %b %Y") if value else ""
    except AttributeError:
        return ""


def _plain_404(context):
    from reckon_sales_agent.conversations.helpcenter import plain404

    plain404.apply(context)
    return context


def get_context(context):
    from reckon_sales_agent.conversations.helpcenter import portals, search, seo
    from reckon_sales_agent.conversations.helpcenter.articles import image_hosts_of
    from reckon_sales_agent.conversations.helpcenter.render import sanitise_html
    from reckon_sales_agent.conversations.helpcenter.strings import LOCALE_NAMES, strings_for

    slug = str(frappe.form_dict.get("portal") or "").lower()[:60]
    rest = str(frappe.form_dict.get("rest") or "")[:200]
    ref = portals.resolve_portal(str(frappe.request.host or ""), f"/help/{slug}") if slug else None
    if not ref:
        return _plain_404(context)      # unknown, private, archived or not subscribed: all look the same, and never a traceback
    route = portals.parse_route(rest, ref.locales)
    if route.kind == "notfound":
        return _plain_404(context)
    if route.kind in ("sitemap", "robots"):
        _redirect(f"/api/method/reckon_sales_agent.api_help_public.{route.kind}?portal={ref.slug}", False)

    locale = route.locale or ref.default_locale
    t = strings_for(locale)
    base_url = frappe.utils.get_url()
    titles = portals.portal_titles(ref.name, locale)
    row = frappe.db.get_value("Help Portal", ref.name, ["image_domains", "hide_from_search_engines"], as_dict=True) or {}
    image_hosts = image_hosts_of(row.get("image_domains"))
    noindex = bool(row.get("hide_from_search_engines"))
    page = {"kind": route.kind, "title": titles["title"], "tagline": titles["tagline"], "categories": [], "articles": [],
            "article": None, "related": [], "query": "", "hits": [], "category": None}
    translations = {loc: None for loc in ref.locales}
    description = titles["tagline"] or titles["title"]
    page_title = titles["title"]
    faq_text = None

    cats, art, missing = {}, None, False
    if route.kind == "category":
        cats = {c["slug"]: c for c in portals.list_categories(ref.name, locale)}
        missing = (route.slug or "") not in cats
    elif route.kind == "article":
        art = portals.public_article(ref.name, locale, route.slug or "")
        if not art:
            moved = portals.redirect_target(ref.name, locale, route.slug or "")
            if moved:
                _redirect(seo.path_for(ref.slug, locale, "article", moved))
            missing = True
    if missing:
        # A page that is gone on a real help center: a friendly page with the way back, never a bare error (status 404).
        page["kind"] = "notfound"
        frappe.local.response["http_status_code"] = 404
        noindex = True
        page_title = t["not_found"]
    elif route.kind == "home":
        page["categories"] = portals.list_categories(ref.name, locale)
        page["articles"] = portals.list_articles(ref.name, locale, None, 12)
    elif route.kind == "category":
        cat = cats.get(route.slug or "")
        page.update(category=cat, articles=portals.list_articles(ref.name, locale, cat["name"], 200),
                    categories=[c for c in cats.values() if c.get("parent_category") == cat["name"]])
        page_title, description = cat["title"], cat.get("description") or titles["title"]
        translations = {locale: route.slug}
    elif route.kind == "search":
        query = " ".join(str(frappe.form_dict.get("q") or "").split())[:200]
        page["query"] = query
        if query:
            page["hits"] = search.search(ref.company, ref.name, locale, query, 20)
            if not page["hits"]:
                search.record_search_gap(ref.name, query)
        page_title = f"{t['search_button']} | {titles['title']}"
        noindex = True      # search result pages are never indexed
    else:  # article
        meta_row = frappe.db.get_value("Help Article", art.name, ["noindex", "seo_title", "is_faq", "modified", "category",
                                                                 "body_text"], as_dict=True) or {}
        page["article"] = {"title": art.title, "summary": art.summary, "body_html": sanitise_html(art.body_html, image_hosts),
                           "published": _date(art.published_at), "updated": _date(meta_row.get("modified")),
                           "id": art.name, "slug": art.slug}
        page["related"] = portals.related_articles(ref.name, locale, art.name, art.category, 4)
        translations = art.translations
        page_title = meta_row.get("seo_title") or art.title
        description = art.summary or (meta_row.get("body_text") or "")[:160]
        noindex = noindex or bool(meta_row.get("noindex"))
        if meta_row.get("is_faq"):
            faq_text = (meta_row.get("body_text") or "")[:1500]
        from reckon_sales_agent.api_help_public import _client_hash

        try:
            portals.count_view(art.name, _client_hash())
        except Exception:  # noqa: BLE001 - counting never breaks a page
            pass

    meta = seo.page_meta(base_url=base_url, portal=ref.slug, locale=locale, kind=route.kind if route.kind in ("article", "category") and not missing else "home",
                         title=page_title, description=description, slug=route.slug if route.kind == "article" else None,
                         site_name=titles["title"], noindex=noindex, translations=translations, faq_text=faq_text)
    context.headers = _headers(noindex, image_hosts, cache_control(route.kind, missing))
    try:
        for name, value in context.headers.items():
            frappe.local.response_headers.set(name, value)
    except Exception:  # noqa: BLE001 - a missing header object must not break the page
        pass
    context.no_header = context.no_breadcrumbs = context.no_sidebar = 1
    context.show_sidebar = 0
    context.title = meta["title"]
    context.update(link=lambda kind, item=None: seo.path_for(ref.slug, locale, kind, item), h=page, meta=meta, t=t, locale=locale, portal_slug=ref.slug, accent=_accent(titles["colour"]),
                   contact_url=titles["contact_url"], languages=[{"code": loc, "name": LOCALE_NAMES.get(loc, loc),
                                                                  "current": loc == locale,
                                                                  "href": seo.path_for(ref.slug, loc, route.kind if route.kind in
                                                                                       ("home", "article") and not missing else "home",
                                                                                       translations.get(loc))}
                                                                 for loc in ref.locales if loc in translations or
                                                                 route.kind != "article" or missing],
                   home_path=seo.path_for(ref.slug, locale, "home"), search_path=seo.path_for(ref.slug, locale, "search"),
                   api="/api/method/reckon_sales_agent.api_help_public.", dir="ltr")
    return context
