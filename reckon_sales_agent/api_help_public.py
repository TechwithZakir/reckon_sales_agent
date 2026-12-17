"""Public Help Center calls (CA4): search, "was this helpful", sitemap and robots. Open to anyone, so reviewed with care.

Every call takes a help center address (the slug) only. The Company is read from that help center on the server, the
help center must be published and its Company subscribed, and nothing about another Company is ever returned. Calls are rate
limited. Visitors are told apart only by a daily salted hash of their address; the address itself is never stored.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.contracts.errors import SalesAgentError, ValidationFailed

PUBLIC_SEARCH_LIMIT = {"limit": 60, "seconds": 60}
PUBLIC_FEEDBACK_LIMIT = {"limit": 20, "seconds": 300}
PUBLIC_FEED_LIMIT = {"limit": 30, "seconds": 60}
SEARCH_DEFAULT_LIMIT = 8


def _modules():
    from reckon_sales_agent.conversations.helpcenter import feedback, portals, search, seo

    return feedback, portals, search, seo


def _client_hash() -> str:
    from reckon_sales_agent.conversations.helpcenter import feedback
    from reckon_sales_agent.conversations.widget.store import client_ip

    secret = str(frappe.conf.get("encryption_key") or frappe.local.site)
    return feedback.hash_ip(client_ip(), frappe.utils.today(), secret)


def respond(fn):
    try:
        return {"ok": True, "data": fn()}
    except SalesAgentError as exc:
        return {"ok": False, "error": exc.message_for_user}


def _public_portal(portal: str):
    from reckon_sales_agent.conversations.helpcenter.portals import resolve_portal

    slug = str(portal or "").strip().lower()[:60]
    ref = resolve_portal(str(getattr(frappe.request, "host", "") or ""), f"/help/{slug}") if slug else None
    if not ref:
        raise ValidationFailed("That help center was not found.")
    return ref


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(**PUBLIC_SEARCH_LIMIT)
def help_search(portal: str, q: str = "", locale: str = "en"):
    def run():
        ref = _public_portal(portal)
        search = _modules()[2]
        loc = locale if locale in ref.locales else ref.default_locale
        query = " ".join(str(q or "").split())[:200]
        hits = search.search(ref.company, ref.name, loc, query, SEARCH_DEFAULT_LIMIT) if query else []
        if query and not hits:
            search.record_search_gap(ref.name, query)
        return {"hits": [{"title": h.title, "slug": h.slug, "snippet": h.snippet} for h in hits], "locale": loc}

    return respond(run)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(**PUBLIC_FEEDBACK_LIMIT)
def help_feedback(portal: str, article: str, helpful: Any = 1, comment: str | None = None):
    def run():
        ref = _public_portal(portal)
        saved = _modules()[0].record_feedback(ref.name, str(article or "")[:140],
                                              str(helpful).lower() in ("1", "true", "yes"), comment, _client_hash())
        return {"saved": bool(saved)}

    return respond(run)


def _xml_response(body: str, mimetype: str, status: int = 200):
    from werkzeug.wrappers import Response

    response = Response(body, mimetype=mimetype, status=status)
    # A missing help center is a plain 404 that is never cached, so a help center that goes private or is archived is gone at once.
    response.headers["Cache-Control"] = "public, max-age=900" if status == 200 else "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(**PUBLIC_FEED_LIMIT)
def sitemap(portal: str):
    portals, seo = _modules()[1], _modules()[3]
    try:
        ref = _public_portal(portal)
    except ValidationFailed:
        return _xml_response("Not found", "text/plain", 404)
    if ref.hide_from_search_engines:
        return _xml_response(seo.sitemap_xml(frappe.utils.get_url(), ref.slug, []), "application/xml")
    entries = portals.sitemap_entries(ref)
    return _xml_response(seo.sitemap_xml(frappe.utils.get_url(), ref.slug, entries), "application/xml")


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(**PUBLIC_FEED_LIMIT)
def robots(portal: str):
    seo = _modules()[3]
    try:
        ref = _public_portal(portal)
    except ValidationFailed:
        return _xml_response("User-agent: *\nDisallow: /\n", "text/plain", 404)
    return _xml_response(seo.robots_txt(frappe.utils.get_url(), ref.slug, ref.hide_from_search_engines), "text/plain")
