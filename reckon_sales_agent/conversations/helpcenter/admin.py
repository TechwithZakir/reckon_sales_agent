"""Help Center admin services for the Desk pages: help centers, categories, article lists, previews, versions, imports.

Every function takes the Company first (resolved on the server by the API) and re-checks that each record belongs to it.
Setup changes (help centers, categories) need the ``manage_help`` action; writing articles has its own role rules in
``articles.py``. Pure helpers (``clean_portal_data``, ``clean_category_data``) hold the rules so they can be tested alone.
"""

from __future__ import annotations

import json

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.helpcenter import articles, importer, portals
from reckon_sales_agent.conversations.helpcenter.render import render_markdown
from reckon_sales_agent.conversations.i18n import Msg

LOCALES = ("en", "bn")
MAX_LIST = 200
COLOUR_OK = "#0123456789abcdefABCDEF"


def _text(value, limit: int, what: str, required: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise ValidationFailed(Msg("Please fill in {0}.", what))
    if len(text) > limit:
        raise ValidationFailed(Msg("{0} is too long (at most {1} characters).", what[:1].upper() + what[1:], limit))
    return text


def clean_portal_data(data: dict) -> dict:
    """The fields of a help center that a person may set, checked."""
    out: dict = {}
    if "title" in data:
        out["title"] = _text(data.get("title"), 140, "the name", True)
    if "slug" in data:
        slug = str(data.get("slug") or "").strip().lower()
        if not portals.valid_portal_slug(slug):
            raise ValidationFailed("The address can use lower-case letters, numbers and single dashes (3 to 40 characters), "
                                   "and some words are kept for the system. Please choose another.")
        out["slug"] = slug
    if "default_locale" in data:
        if data["default_locale"] not in LOCALES:
            raise ValidationFailed("Choose English or Bangla as the main language.")
        out["default_locale"] = data["default_locale"]
    if "locales" in data:
        wanted = [x for x in (data.get("locales") or []) if x in LOCALES]
        out["locales"] = list(dict.fromkeys(wanted))
    if "colour" in data:
        colour = str(data.get("colour") or "").strip()
        if colour and not (len(colour) in (4, 7) and colour.startswith("#") and set(colour) <= set(COLOUR_OK)):
            raise ValidationFailed("Use a colour like #1a73e8.")
        out["colour"] = colour
    if "custom_domain" in data:
        domain = str(data.get("custom_domain") or "").strip().lower().removeprefix("https://").split("/")[0]
        if domain and (len(domain) > 253 or "." not in domain or not all(c.isalnum() or c in ".-" for c in domain)):
            raise ValidationFailed("That domain does not look right.")
        out["custom_domain"] = domain
    if "contact_url" in data:
        url = str(data.get("contact_url") or "").strip()
        if url and not url.lower().startswith(("https://", "mailto:")):
            raise ValidationFailed("The contact link must start with https:// or mailto:.")
        out["contact_url"] = url[:300]
    if "image_domains" in data:
        out["image_domains"] = "\n".join(sorted(articles.image_hosts_of(data.get("image_domains"))))[:1000]
    if "hide_from_search_engines" in data:
        out["hide_from_search_engines"] = 1 if data["hide_from_search_engines"] else 0
    if "show_chat_widget_inbox" in data:
        out["show_chat_widget_inbox"] = str(data.get("show_chat_widget_inbox") or "").strip()[:140] or None
    return out


def clean_category_data(data: dict) -> dict:
    out: dict = {}
    if "title" in data:
        out["title"] = _text(data.get("title"), 140, "the name", True)
    if "description" in data:
        out["description"] = _text(data.get("description"), 300, "the description")
    if "position" in data:
        try:
            out["position"] = max(0, min(int(data.get("position") or 0), 10000))
        except (TypeError, ValueError):
            raise ValidationFailed("The order must be a number.") from None
    if "locale" in data:
        if data["locale"] not in LOCALES:
            raise ValidationFailed("Choose English or Bangla.")
        out["locale"] = data["locale"]
    for key in ("portal", "parent_category"):
        if key in data:
            out[key] = str(data.get(key) or "").strip()[:140]
    return out


def _frappe():
    import frappe

    return frappe


def _need_manage(ctx) -> None:
    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "manage_help")


def _own_portal(company: str, portal: str):
    frappe = _frappe()
    row = frappe.db.get_value("Help Portal", portal, "company")
    if not row or row != company:
        raise PermissionDenied("You do not have access to that help center.")
    return frappe.get_doc("Help Portal", portal)


# --------------------------------------------------------------------------- help centers


def portal_row(doc) -> dict:
    return {"id": doc.name, "title": doc.title, "slug": doc.slug, "default_locale": doc.default_locale,
            "locales": [r.locale for r in doc.get("locales") or []], "custom_domain": doc.custom_domain or "",
            "colour": doc.colour or "", "hide_from_search_engines": int(doc.hide_from_search_engines or 0),
            "published": int(doc.published or 0), "contact_url": doc.contact_url or "",
            "image_domains": doc.get("image_domains") or "", "show_chat_widget_inbox": doc.show_chat_widget_inbox or "",
            "path": f"/help/{doc.slug}"}


def list_portals(company: str) -> list[dict]:
    frappe = _frappe()
    out = []
    for name in frappe.get_all("Help Portal", filters={"company": company}, pluck="name", limit=50):
        row = portal_row(frappe.get_doc("Help Portal", name))
        counts = {s: frappe.db.count("Help Article", {"company": company, "portal": name, "status": s})
                  for s in ("Draft", "In review", "Published", "Archived")}
        out.append({**row, "counts": counts})
    return out


def save_portal(company: str, ctx, data: dict, name: str | None = None) -> str:
    frappe = _frappe()
    _need_manage(ctx)
    clean = clean_portal_data(data)
    locales = clean.pop("locales", None)
    if name:
        doc = _own_portal(company, name)
    else:
        if not clean.get("title") or not clean.get("slug"):
            raise ValidationFailed("Give the help center a name and an address.")
        doc = frappe.new_doc("Help Portal")
        doc.company = company
        doc.published = 0
    doc.update(clean)
    if locales is not None or not name:
        wanted = list(dict.fromkeys([doc.default_locale or "en", *(locales or [])]))
        doc.set("locales", [{"locale": loc, "title": doc.title} for loc in wanted])
    doc.flags.ignore_permissions = True
    doc.save() if name else doc.insert()
    return doc.name


def set_portal_published(company: str, ctx, name: str, published: bool) -> None:
    _need_manage(ctx)
    doc = _own_portal(company, name)
    if published and not _frappe().db.count("Help Article", {"company": company, "portal": name, "status": "Published"}):
        raise ValidationFailed("Publish at least one article before opening the help center to the public.")
    doc.published = 1 if published else 0
    doc.flags.ignore_permissions = True
    doc.save()


# --------------------------------------------------------------------------- categories


def list_categories_admin(company: str, portal: str) -> list[dict]:
    _own_portal(company, portal)
    frappe = _frappe()
    rows = frappe.get_all("Help Category", filters={"company": company, "portal": portal},
                          fields=["name", "title", "slug", "description", "position", "locale", "parent_category"],
                          order_by="locale asc, position asc, title asc", limit=MAX_LIST)
    for r in rows:
        r["articles"] = frappe.db.count("Help Article", {"company": company, "category": r["name"]})
    return rows


def save_category(company: str, ctx, data: dict, name: str | None = None) -> str:
    frappe = _frappe()
    _need_manage(ctx)
    clean = clean_category_data(data)
    if name:
        doc = frappe.get_doc("Help Category", name)
        if doc.company != company:
            raise PermissionDenied("You do not have access to that category.")
        clean.pop("portal", None)
    else:
        if not clean.get("title") or not clean.get("portal"):
            raise ValidationFailed("Give the category a name and choose a help center.")
        _own_portal(company, clean["portal"])
        doc = frappe.new_doc("Help Category")
        doc.company = company
        clean.setdefault("locale", "en")
    parent = clean.get("parent_category")
    if parent:
        row = frappe.db.get_value("Help Category", parent, ["company", "portal"], as_dict=True)
        if not row or row["company"] != company or row["portal"] != (doc.portal or clean.get("portal")) or parent == doc.name:
            raise ValidationFailed("Choose a parent category from the same help center.")
    doc.update(clean)
    if not doc.get("slug"):
        taken = set(frappe.get_all("Help Category", filters={"company": company, "portal": doc.portal}, pluck="slug"))
        doc.slug = articles.slugify(doc.title, taken)
    doc.flags.ignore_permissions = True
    doc.save() if name else doc.insert()
    return doc.name


def delete_category(company: str, ctx, name: str) -> None:
    frappe = _frappe()
    _need_manage(ctx)
    doc = frappe.get_doc("Help Category", name)
    if doc.company != company:
        raise PermissionDenied("You do not have access to that category.")
    if frappe.db.count("Help Article", {"company": company, "category": name}):
        raise ValidationFailed("Move or archive the articles in this category first.")
    if frappe.db.count("Help Category", {"company": company, "parent_category": name}):
        raise ValidationFailed("Remove the sub-categories first.")
    doc.flags.ignore_permissions = True
    doc.delete()


# An article that was never published can be removed for good; one that was ever public is only archived, so the old web
# address keeps pointing to a plain "moved or removed" page and the history stays.
DELETABLE_STATUSES = ("Draft", "In review")


def can_delete_article(status: str | None, published_at) -> bool:
    """Pure rule: only a draft or an article in review that was never published."""
    return status in DELETABLE_STATUSES and not published_at


def delete_article(company: str, ctx, article: str) -> None:
    """Permanently delete a never-published article of this Company (managers). Leaves one audit entry (ids only)."""
    from reckon_sales_agent.conversations import service

    frappe = _frappe()
    _need_manage(ctx)
    row = frappe.db.get_value("Help Article", article, ["name", "company", "portal", "locale", "status", "published_at"], as_dict=True)
    if not row or row["company"] != company:
        raise PermissionDenied("You do not have access to that article.")
    if not can_delete_article(row["status"], row["published_at"]):
        raise ValidationFailed("This article was published once, so it cannot be deleted. Archive it instead.")
    frappe.delete_doc("Help Article", article, ignore_permissions=True, force=True)
    service.audit(company, None, "help_article_deleted", getattr(ctx, "user", None), "User",
                  {"article": article, "portal": row["portal"], "locale": row["locale"], "status": row["status"]})


# --------------------------------------------------------------------------- articles (lists, one, preview, versions, import)

LIST_FIELDS = ["name", "title", "slug", "status", "locale", "category", "author", "modified", "published_at", "view_count",
               "helpful_yes", "helpful_no", "translation_group", "is_faq"]


def list_articles_admin(company: str, portal: str, status: str | None = None, locale: str | None = None,
                        search: str | None = None, start: int = 0, limit: int = 50) -> dict:
    _own_portal(company, portal)
    frappe = _frappe()
    filters: dict = {"company": company, "portal": portal}
    if status in ("Draft", "In review", "Published", "Archived"):
        filters["status"] = status
    if locale in LOCALES:
        filters["locale"] = locale
    like = {"title": ["like", f"%{str(search).strip()[:80]}%"]} if search and str(search).strip() else None
    rows = frappe.get_all("Help Article", filters=filters, or_filters=like, fields=LIST_FIELDS, order_by="modified desc",
                          start=max(0, int(start or 0)), limit=max(1, min(int(limit or 50), 100)))
    total = frappe.db.count("Help Article", filters)
    return {"rows": [{**r, "modified": str(r["modified"])} for r in rows], "total": total}


def get_article(company: str, article: str) -> dict:
    frappe = _frappe()
    doc = frappe.get_doc("Help Article", article)
    if doc.company != company:
        raise PermissionDenied("You do not have access to that article.")
    used = frappe.db.count("Conv Knowledge Chunk", {"company": company, "ref_doctype": "Help Article", "ref_name": article,
                                                    "archived": 0})
    siblings = []
    if doc.translation_group:
        siblings = frappe.get_all("Help Article", filters={"company": company, "translation_group": doc.translation_group,
                                                           "name": ["!=", article]},
                                  fields=["name", "locale", "title", "status"], limit=5)
    return {"id": doc.name, "portal": doc.portal, "category": doc.category, "locale": doc.locale, "title": doc.title,
            "slug": doc.slug, "summary": doc.summary or "", "body_markdown": doc.body_markdown or "", "status": doc.status,
            "author": doc.author, "version": int(doc.version or 0), "is_faq": int(doc.is_faq or 0),
            "noindex": int(doc.noindex or 0), "seo_title": doc.seo_title or "", "views": int(doc.view_count or 0),
            "helpful_yes": int(doc.helpful_yes or 0), "helpful_no": int(doc.helpful_no or 0),
            "used_by_assistant": bool(used), "assistant_passages": used, "translations": siblings,
            "translation_group": doc.translation_group or "",
            "can_delete": can_delete_article(doc.status, doc.published_at)}


def new_translation(company: str, actor: str, article: str, locale: str) -> str:
    """Start a draft translation: a copy in the other language that shares the translation group."""
    frappe = _frappe()
    src = frappe.get_doc("Help Article", article)
    if src.company != company:
        raise PermissionDenied("You do not have access to that article.")
    if locale not in LOCALES or locale == src.locale:
        raise ValidationFailed("Choose the other language.")
    group = src.translation_group or src.name
    if frappe.db.exists("Help Article", {"company": company, "translation_group": group, "locale": locale}):
        raise ValidationFailed("There is already a translation in that language.")
    if not src.translation_group:
        frappe.db.set_value("Help Article", src.name, "translation_group", group, update_modified=False)
    return articles.save_article(company, actor, {"portal": src.portal, "locale": locale, "title": src.title,
                                                  "summary": src.summary or "", "body_markdown": src.body_markdown or "",
                                                  "translation_group": group})


def preview(company: str, portal: str, markdown: str) -> str:
    """Safe HTML for the editor's preview: the same renderer and the same picture rules as the public page."""
    row = _own_portal(company, portal)
    return render_markdown(str(markdown or "")[:60000], articles.image_hosts_of(row.get("image_domains")))


def versions(company: str, article: str) -> list[dict]:
    frappe = _frappe()
    if frappe.db.get_value("Help Article", article, "company") != company:
        raise PermissionDenied("You do not have access to that article.")
    rows = frappe.get_all("Version", filters={"ref_doctype": "Help Article", "docname": article},
                          fields=["name", "creation", "owner", "data"], order_by="creation desc", limit=30)
    out = []
    for r in rows:
        try:
            changed = [c[0] for c in (json.loads(r["data"] or "{}").get("changed") or []) if c and c[0]]
        except (ValueError, TypeError):
            changed = []
        out.append({"id": r["name"], "when": str(r["creation"]), "by": r["owner"],
                    "changed": [c for c in changed if c not in ("body_html", "body_text", "modified")][:8]})
    return out


def import_page(company: str, url: str) -> dict:
    """Title and Markdown from a public web page for the writer to review. Nothing is saved. Needs an active subscription."""
    from reckon_sales_agent.usage import assert_entitled

    assert_entitled(company)
    try:
        title, markdown = importer.fetch_page(url)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from None
    return {"title": title[:140], "body_markdown": markdown[:60000]}


def import_text(company: str, text: str) -> dict:
    """Title and Markdown from pasted text (a Company is needed only so the call is made on its behalf)."""
    title, markdown = importer.text_to_markdown(str(text or "")[:120000])
    if not markdown.strip():
        raise ValidationFailed("There was no text to import.")
    return {"title": title[:140], "body_markdown": markdown[:60000]}
