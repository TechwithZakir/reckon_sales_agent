"""Help articles: save, publish, archive, slugs and the rules behind them. Owner: CA4.

The rules are pure functions (``clean_article_data``, ``plan_save``, ``plan_status``, ``slugify``) so they are tested
without a database; the Frappe functions below only load, call the rules and write. Company is the first argument of
every service function and is checked against the portal and every record touched. Slugs are unique per Company,
portal and language, enforced here under a lock (a plain ``unique`` column would be unique across all Companies).
Who may do what (decision D2): agents write drafts and send them for review (their own, never a published article);
managers and admins publish, unpublish, archive and edit anything.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field

from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError, ValidationFailed
from reckon_sales_agent.conversations.helpcenter.portals import LOCALES, history_of
from reckon_sales_agent.conversations.helpcenter.render import (  # noqa: F401  (render_markdown is part of this module's contract)
    markdown_to_text,
    render_markdown,
)
from reckon_sales_agent.conversations.helpcenter.search import BENGALI, ZWJ
from reckon_sales_agent.conversations.i18n import Msg

MAX_SLUG = 60
MAX_TITLE = 140
MAX_SUMMARY = 320
MAX_BODY = 100_000
MAX_HISTORY = 20
EDITABLE_STATUS = ("Draft", "In review")
MANAGER_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser",
                           "System Manager"})
AUTHOR_ROLES = MANAGER_ROLES | {"Reckon Sales Agent User"}
GROUP = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


# --------------------------------------------------------------------------- slugs

def _slug_char(ch: str, prev: str, nxt: str) -> bool:
    if ch == ZWJ:
        return bool(BENGALI.match(prev or "") and BENGALI.match(nxt or ""))
    return unicodedata.category(ch)[0] in "LNM"


def slugify(title: str, taken: set[str]) -> str:
    """A URL slug from a title. Keeps Latin letters, digits and Bengali letters with their vowel signs (no
    transliteration), turns everything else into one hyphen, and adds ``-2``, ``-3`` until it is not in ``taken``."""
    text = unicodedata.normalize("NFC", str(title or "")).casefold()
    out: list[str] = []
    for i, ch in enumerate(text):
        keep = _slug_char(ch, text[i - 1] if i else "", text[i + 1] if i + 1 < len(text) else "")
        if keep:
            out.append(ch)
        elif out and out[-1] != "-":
            out.append("-")
    base = "".join(out).strip("-")[:MAX_SLUG].strip("-") or "article"
    taken_folded = {t.casefold() for t in taken}
    if base not in taken_folded:
        return base
    n = 2
    while True:
        suffix = f"-{n}"
        candidate = base[: MAX_SLUG - len(suffix)].rstrip("-") + suffix
        if candidate not in taken_folded:
            return candidate
        n += 1


def valid_slug(slug: str) -> bool:
    text = unicodedata.normalize("NFC", str(slug or ""))
    if not text or len(text) > MAX_SLUG + 8 or text != text.casefold() or text.startswith("-") or text.endswith("-"):
        return False
    return all(_slug_char(ch, text[i - 1] if i else "", text[i + 1] if i + 1 < len(text) else "") or ch == "-"
               for i, ch in enumerate(text)) and "--" not in text


# --------------------------------------------------------------------------- pure rules

@dataclass(frozen=True)
class SavePlan:
    fields: dict
    slug_changed: bool = False
    notes: list[str] = field(default_factory=list)


def _text(value, limit: int, what: str, required: bool = False) -> str:
    text = unicodedata.normalize("NFC", str(value or "")).replace("\x00", "").strip()
    if required and not text:
        raise ValidationFailed(Msg("Add {0}.", what))
    if len(text) > limit:
        raise ValidationFailed(Msg("Keep {0} under {1:,} characters.", what, limit))
    return text


def clean_article_data(data: dict, *, partial: bool = False) -> dict:
    """The fields an author may set, trimmed and checked. Status, author, counters and HTML are never taken from here."""
    out: dict = {}
    if "title" in data or not partial:
        out["title"] = " ".join(_text(data.get("title"), MAX_TITLE, "a title", required=True).split())
    if "summary" in data:
        out["summary"] = " ".join(_text(data.get("summary"), MAX_SUMMARY, "the summary").split())
    if "body_markdown" in data:
        out["body_markdown"] = str(data.get("body_markdown") or "").replace("\x00", "")
        if len(out["body_markdown"]) > MAX_BODY:
            raise ValidationFailed(Msg("Keep the article under {0:,} characters.", MAX_BODY))
    if "locale" in data:
        if data["locale"] not in LOCALES:
            raise ValidationFailed("Choose English or Bangla.")
        out["locale"] = data["locale"]
    for key in ("category", "portal"):
        if key in data:
            out[key] = _text(data.get(key), 140, "the " + key) or None
    if "slug" in data and str(data.get("slug") or "").strip():
        slug = unicodedata.normalize("NFC", str(data["slug"]).strip()).casefold()
        if not valid_slug(slug):
            raise ValidationFailed("The web address can use letters, numbers and single hyphens only.")
        out["slug"] = slug
    if "translation_group" in data:
        group = str(data.get("translation_group") or "").strip()
        if group and not GROUP.match(group):
            raise ValidationFailed("The translation link can use letters, numbers, hyphens and underscores only.")
        out["translation_group"] = group or None
    for key in ("is_faq", "noindex"):
        if key in data:
            out[key] = 1 if str(data.get(key)).lower() in ("1", "true", "yes") else 0
    if "seo_title" in data:
        out["seo_title"] = " ".join(_text(data.get("seo_title"), 70, "the page title").split())
    if "position" in data:
        try:
            out["position"] = max(0, min(int(data["position"]), 100000))
        except (TypeError, ValueError):
            raise ValidationFailed("The position must be a number.") from None
    return out


def can_edit(roles: set[str] | frozenset[str], actor: str, author: str | None, status: str) -> bool:
    """Managers edit anything; an agent edits only their own drafts (not published or archived articles)."""
    if roles & MANAGER_ROLES:
        return True
    return bool(roles & AUTHOR_ROLES) and author == actor and status in EDITABLE_STATUS


def plan_save(existing: dict | None, clean: dict, taken: set[str], actor: str, roles: set[str] | frozenset[str],
              now) -> SavePlan:
    """What to write for a save. ``taken`` holds the slugs already used by *other* articles of the same Company, portal and
    language. Raises ``PermissionDenied`` when the person may not edit this article."""
    if existing and not can_edit(roles, actor, existing.get("author"), existing.get("status") or "Draft"):
        raise PermissionDenied("You can only edit your own drafts. Ask a manager to change a published article.")
    if not existing and not (roles & AUTHOR_ROLES):
        raise PermissionDenied("Ask a Sales Agent user, manager or admin to write articles.")
    fields = dict(clean)
    status = (existing or {}).get("status") or "Draft"
    title = fields.get("title") or (existing or {}).get("title") or ""
    wanted = fields.get("slug")
    current = (existing or {}).get("slug")
    if wanted:
        if wanted.casefold() in {t.casefold() for t in taken}:
            raise ValidationFailed("Another article already uses that web address. Choose a different one.")
        slug = wanted
    elif current:
        slug = current
    else:
        slug = slugify(title, taken)
    fields["slug"] = slug
    changed = bool(current) and slug != current
    if changed and status == "Published":
        history = history_of((existing or {}).get("slug_history_json"))
        history = [s for s in dict.fromkeys([*history, current]) if s != slug][-MAX_HISTORY:]
        fields["slug_history_json"] = json.dumps(history, ensure_ascii=False)
    fields["version"] = int((existing or {}).get("version") or 0) + 1
    if not existing:
        fields.update(status="Draft", author=actor)
    return SavePlan(fields=fields, slug_changed=changed)


STATUS_MOVES = {
    "publish": ({"Draft", "In review", "Archived"}, "Published"),
    "unpublish": ({"Published"}, "Draft"),
    "archive": ({"Draft", "In review", "Published"}, "Archived"),
    "submit": ({"Draft"}, "In review"),
}


def plan_status(action: str, current: str, roles: set[str] | frozenset[str], has_title: bool, has_body: bool) -> str:
    """The new status for publish, unpublish, archive or submit, or an error in plain words."""
    if action not in STATUS_MOVES:
        raise ValidationFailed("That action is not available.")
    allowed_from, target = STATUS_MOVES[action]
    if action == "submit":
        if not roles & AUTHOR_ROLES:
            raise PermissionDenied("You cannot send articles for review.")
    elif not roles & MANAGER_ROLES:
        raise PermissionDenied("Ask a Sales Agent manager or admin to publish or archive articles.")
    if current not in allowed_from:
        raise ValidationFailed(Msg("A {0} article cannot be moved that way.", current.lower()))
    if action == "publish" and not (has_title and has_body):
        raise ValidationFailed("Add a title and some text before publishing.")
    return target


def derived_fields(markdown: str, image_hosts: set[str] | None, link_hosts: set[str] | None = None) -> dict:
    """The stored copies computed from the Markdown: sanitised HTML and plain text for search."""
    return {"body_html": render_markdown(markdown, image_hosts, link_hosts), "body_text": markdown_to_text(markdown)[:60000]}


# --------------------------------------------------------------------------- Frappe side

def _frappe():
    import frappe

    return frappe


def _roles(actor: str) -> set[str]:
    return set(_frappe().get_roles(actor))


def _portal(company: str, portal: str) -> dict:
    row = _frappe().db.get_value("Help Portal", portal, ["name", "company", "image_domains"], as_dict=True)
    if not row or row["company"] != company:
        raise PermissionDenied("You do not have access to that help center.")
    return row


def image_hosts_of(text: str | None) -> set[str]:
    """Hosts a Company lists for article pictures (one per line, ``cdn.example.com``). https only is enforced on render."""
    hosts = set()
    for line in str(text or "").replace(",", "\n").splitlines():
        host = line.strip().lower().removeprefix("https://").split("/")[0]
        if host and re.fullmatch(r"[a-z0-9.-]{3,253}", host) and "." in host:
            hosts.add(host)
    return hosts


def _article(company: str, article: str):
    frappe = _frappe()
    row = frappe.db.get_value("Help Article", article, ["name", "company"], as_dict=True)
    if not row or row["company"] != company:
        raise PermissionDenied("You do not have access to that article.")
    return frappe.get_doc("Help Article", article)


def taken_slugs(company: str, portal: str, locale: str, exclude: str | None = None) -> set[str]:
    rows = _frappe().get_all("Help Article", filters={"company": company, "portal": portal, "locale": locale},
                             fields=["name", "slug"], limit=5000)
    return {r["slug"] for r in rows if r["name"] != exclude and r["slug"]}


def save_article(company: str, actor: str, data: dict, name: str | None = None) -> str:
    """Create a draft or update an article. Returns the article name."""
    from frappe.utils import now_datetime
    from frappe.utils.synchronization import filelock

    frappe = _frappe()
    clean = clean_article_data(data, partial=bool(name))
    roles = _roles(actor)
    existing = _article(company, name) if name else None
    portal = (existing.portal if existing else clean.get("portal")) or ""
    if not portal:
        raise ValidationFailed("Choose a help center first.")
    portal_row = _portal(company, portal)
    locale = clean.get("locale") or (existing.locale if existing else "en")
    allowed_locales = frappe.get_all("Help Portal Locale", filters={"parent": portal, "parenttype": "Help Portal"},
                                     pluck="locale") or ["en"]
    default = frappe.db.get_value("Help Portal", portal, "default_locale") or "en"
    if locale not in {default, *allowed_locales}:
        raise ValidationFailed("This help center does not offer that language yet. Add it to the help center first.")
    category = clean.get("category", existing.category if existing else None)
    if category:
        cat = frappe.db.get_value("Help Category", category, ["company", "portal", "locale"], as_dict=True)
        if not cat or cat["company"] != company or cat["portal"] != portal or cat["locale"] != locale:
            raise ValidationFailed("Choose a category from this help center in the same language.")
    clean.update(portal=portal, locale=locale)
    with filelock(f"help_slug_{portal}_{locale}", timeout=15):
        plan = plan_save(
            {k: existing.get(k) for k in ("author", "status", "slug", "title", "version", "slug_history_json")}
            if existing else None,
            clean, taken_slugs(company, portal, locale, exclude=existing.name if existing else None), actor, roles,
            now_datetime())
        values = dict(plan.fields)
        markdown = values.get("body_markdown", existing.body_markdown if existing else "")
        if "body_markdown" in values or not existing or "locale" in values:
            values.update(derived_fields(markdown or "", image_hosts_of(portal_row.get("image_domains"))))
        if existing:
            existing.update(values)
            existing.flags.ignore_permissions = True
            existing.save()
            doc = existing
        else:
            doc = frappe.get_doc({"doctype": "Help Article", "company": company, **values})
            doc.flags.ignore_permissions = True
            doc.insert()
    return doc.name


def _move(company: str, article: str, actor: str, action: str) -> None:
    from frappe.utils import now_datetime

    doc = _article(company, article)
    target = plan_status(action, doc.status, _roles(actor), bool(doc.title), bool((doc.body_markdown or "").strip()))
    if action == "submit" and not can_edit(_roles(actor), actor, doc.author, doc.status):
        raise PermissionDenied("You can only send your own drafts for review.")
    doc.status = target
    if target == "Published" and not doc.published_at:
        doc.published_at = now_datetime()
    doc.flags.ignore_permissions = True
    doc.save()


def publish(company: str, article: str, actor: str) -> None:
    """Make an article public (managers). Rendering already happened on save; the reindex follows from the save hook."""
    _move(company, article, actor, "publish")


def unpublish(company: str, article: str, actor: str) -> None:
    _move(company, article, actor, "unpublish")


def submit_for_review(company: str, article: str, actor: str) -> None:
    _move(company, article, actor, "submit")


def archive(company: str, article: str, actor: str) -> None:
    _move(company, article, actor, "archive")


__all__ = ["SalesAgentError", "archive", "clean_article_data", "plan_save", "plan_status", "publish", "render_markdown",
           "save_article", "slugify", "submit_for_review", "unpublish", "valid_slug"]
