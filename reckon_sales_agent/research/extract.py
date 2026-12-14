"""One structured extractor for public business pages (pure: no Frappe imports).

Used by the research parser (a prospect's own website) and the directory crawler (listing pages), so both read
contact details the same way. Order of trust: schema.org JSON-LD, then ``mailto:`` / ``tel:`` / ``wa.me`` links,
then plain text. Nothing here fetches anything or runs page code; input is untrusted.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlsplit

from reckon_sales_agent.discovery.normalize import (
    FREE_MAIL,
    ROLE_LOCALS,
    normalize_domain,
    normalize_email,
    normalize_phone,
    normalize_space,
)

BUSINESS_TYPES = {"localbusiness", "organization", "corporation", "store", "wholesalestore", "pharmacy",
                  "medicalbusiness", "foodestablishment", "professionalservice", "homeandconstructionbusiness",
                  "automotivebusiness", "electronicsstore", "lodgingbusiness", "financialservice"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?880[\s-]?|0)1[3-9]\d{2}[\s-]?\d{3}[\s-]?\d{3}|\+?\d[\d\s().-]{8,16}\d")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
# Addresses that are never a person or a team to write to.
JUNK_LOCALS = {"noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "postmaster", "webmaster",
               "abuse", "privacy", "unsubscribe"}
JUNK_DOMAINS = {"example.com", "example.org", "sentry.io", "wixpress.com", "sentry-next.wixpress.com", "domain.com",
                "email.com", "yourdomain.com", "yoursite.com"}
SALES_LOCALS = {"sales", "business", "enquiry", "inquiry", "marketing"}
GENERAL_LOCALS = {"info", "contact", "hello", "office", "mail"}


# --- social links -------------------------------------------------------------------------------------------

_SOCIAL = {
    "facebook.com": "facebook", "fb.com": "facebook", "linkedin.com": "linkedin", "instagram.com": "instagram",
    "youtube.com": "youtube", "x.com": "x", "twitter.com": "x", "tiktok.com": "tiktok",
}
_NOT_A_PROFILE = {
    "facebook": {"sharer", "sharer.php", "share", "share.php", "plugins", "tr", "dialog", "login", "login.php",
                 "policies", "help", "pages", "groups", "events", "watch", "hashtag", "l.php"},
    "linkedin": {"sharearticle", "sharing", "login", "signup", "feed", "jobs", "pulse", "help", "legal"},
    "instagram": {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "about", "directory"},
    "youtube": {"watch", "embed", "results", "feed", "playlist", "shorts", "redirect", "channels"},
    "x": {"intent", "share", "home", "i", "search", "login", "hashtag", "tos", "privacy"},
    "tiktok": {"discover", "tag", "foryou", "login", "legal"},
}


def normalize_social(url: str | None) -> tuple[str, str] | None:
    """``(network, canonical profile URL)`` for a social profile link, else None.

    Share buttons, post links, logins and bare home pages are not profiles. Tracking parameters are dropped;
    Facebook ``profile.php?id=`` keeps its id.
    """
    href = normalize_space(url)
    if not href.lower().startswith("https://") and not href.lower().startswith("http://"):
        return None
    try:
        parts = urlsplit(href)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("web.")
    network = _SOCIAL.get(host)
    if not network:
        return None
    segments = [unquote(seg) for seg in parts.path.split("/") if seg]
    if not segments or segments[0].lower() in _NOT_A_PROFILE.get(network, set()):
        return None
    base = {"facebook": "https://www.facebook.com", "linkedin": "https://www.linkedin.com",
            "instagram": "https://www.instagram.com", "youtube": "https://www.youtube.com",
            "x": "https://x.com", "tiktok": "https://www.tiktok.com"}[network]
    first = segments[0]
    if network == "facebook" and first.lower() == "profile.php":
        ident = (parse_qs(parts.query).get("id") or [""])[0]
        return (network, f"{base}/profile.php?id={ident}") if ident.isdigit() else None
    if network == "linkedin":
        if first.lower() not in {"company", "in", "school", "showcase"} or len(segments) < 2:
            return None
        return (network, f"{base}/{first.lower()}/{segments[1]}")
    if network == "youtube" and not (first.startswith("@") or first.lower() in {"channel", "c", "user"}):
        return None
    if network == "youtube" and not first.startswith("@"):
        if len(segments) < 2:
            return None
        return (network, f"{base}/{first.lower()}/{segments[1]}")
    if network == "tiktok" and not first.startswith("@"):
        return None
    if not re.fullmatch(r"[\w.@-]{1,100}", first):
        return None
    return (network, f"{base}/{first}")


def whatsapp_number(url: str | None, default_country: str = "880") -> str:
    """The number in a click-to-chat link (wa.me/<n>, api.whatsapp.com/send?phone=<n>, wa.me/message/... gives ''),
    as '+<digits>', else ''."""
    href = normalize_space(url)
    try:
        parts = urlsplit(href)
    except ValueError:
        return ""
    host = (parts.hostname or "").lower().removeprefix("www.")
    if host == "wa.me":
        first = parts.path.strip("/").split("/")[0]
        return normalize_phone("+" + first, default_country) if first.isdigit() else ""
    if host in {"api.whatsapp.com", "web.whatsapp.com", "whatsapp.com"}:
        number = (parse_qs(parts.query).get("phone") or [""])[0]
        number = re.sub(r"\D", "", number)
        return normalize_phone("+" + number, default_country) if number else ""
    return ""


# --- email ranking ------------------------------------------------------------------------------------------

def rank_emails(emails, site_domain: str = "") -> list[str]:
    """Best address first: on the business's own domain, then sales/business roles, then general mailboxes, then
    named people, then free mailboxes. Machine addresses (no-reply, placeholder domains) are dropped."""
    site = normalize_domain(site_domain) or (site_domain or "").lower().removeprefix("www.")
    scored: dict[str, float] = {}
    for raw in emails:
        email = normalize_email(raw)
        if not email or email.endswith(IMAGE_SUFFIXES):
            continue
        local, _, domain = email.partition("@")
        if local in JUNK_LOCALS or domain in JUNK_DOMAINS:
            continue
        score = 0.0
        if site and (domain == site or domain.endswith("." + site)):
            score += 4
        if local in SALES_LOCALS:
            score += 3
        elif local in GENERAL_LOCALS:
            score += 2
        elif local in ROLE_LOCALS:
            score += 1
        else:
            score += 1.5  # a named person
        if domain in FREE_MAIL:
            score -= 1
        scored[email] = max(score, scored.get(email, -99))
    return [e for e, _ in sorted(scored.items(), key=lambda item: (-item[1], item[0]))]


# --- schema.org JSON-LD -------------------------------------------------------------------------------------

def _types(value) -> set[str]:
    values = value if isinstance(value, list) else [value]
    return {str(v).lower() for v in values if v}


def jsonld_items(soup) -> list[dict]:
    """Business-like schema.org nodes (also inside @graph, ItemList and nested ``item``) on the page."""
    items = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                stack.extend(node.get("@graph") or [])
                stack.extend(node.get("itemListElement") or [])
                if isinstance(node.get("item"), dict):
                    stack.append(node["item"])
                if _types(node.get("@type")) & BUSINESS_TYPES:
                    items.append(node)
    return items


def _as_list(value) -> list:
    return value if isinstance(value, list) else [value] if value else []


def jsonld_contacts(item: dict) -> tuple[list[str], list[str], list[str]]:
    """(phones, emails, sameAs links) from one schema.org node, including its ContactPoint entries."""
    phones = [normalize_space(item.get("telephone"))]
    emails = [normalize_space(item.get("email")).removeprefix("mailto:")]
    for point in _as_list(item.get("contactPoint")):
        if isinstance(point, dict):
            phones.append(normalize_space(point.get("telephone")))
            emails.append(normalize_space(point.get("email")).removeprefix("mailto:"))
    same_as = [str(link) for link in _as_list(item.get("sameAs")) if isinstance(link, str)]
    return [p for p in phones if p], [e for e in emails if e], same_as


# --- the page-level extractor -------------------------------------------------------------------------------

@dataclass
class PageContacts:
    emails: list[str] = field(default_factory=list)  # ranked, best first
    phones: list[str] = field(default_factory=list)  # E.164, structured sources first
    whatsapp: list[str] = field(default_factory=list)  # numbers behind wa.me / click-to-chat links only
    social: list[tuple[str, str]] = field(default_factory=list)  # (network, canonical URL)
    organisations: list[dict] = field(default_factory=list)  # name/url/address of JSON-LD businesses


def extract_contacts(soup, text: str, page_url: str, default_country: str = "880",
                     jsonld: list[dict] | None = None) -> PageContacts:
    """Contacts on one page. ``soup`` may already be stripped of scripts: pass ``jsonld`` read beforehand."""
    items = jsonld if jsonld is not None else jsonld_items(soup)
    emails: list[str] = []
    phones: list[str] = []
    whatsapp: list[str] = []
    social: list[tuple[str, str]] = []
    orgs: list[dict] = []

    def add_social(link):
        found = normalize_social(link)
        if found and found not in social:
            social.append(found)

    for item in items:
        item_phones, item_emails, same_as = jsonld_contacts(item)
        emails.extend(item_emails)
        phones.extend(item_phones)
        for link in same_as:
            add_social(link)
        orgs.append({"name": normalize_space(item.get("name"))[:140], "url": normalize_space(item.get("url"))})
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        lower = href.lower()
        if lower.startswith("mailto:"):
            emails.append(unquote(href[7:].split("?")[0]))
        elif lower.startswith("tel:"):
            phones.append(unquote(href[4:]))
        else:
            number = whatsapp_number(href, default_country)
            if number:
                if number not in whatsapp:
                    whatsapp.append(number)
            else:
                add_social(href)
    phones.extend(whatsapp)
    emails.extend(EMAIL_RE.findall(text))
    phones.extend(PHONE_RE.findall(text))

    seen: set[str] = set()
    ordered_phones = []
    for raw in phones:
        number = normalize_phone(raw, default_country)
        if number and number not in seen:
            seen.add(number)
            ordered_phones.append(number)
    host = (urlsplit(page_url).hostname or "").lower()
    return PageContacts(emails=rank_emails(emails, host), phones=ordered_phones, whatsapp=whatsapp,
                        social=social[:10], organisations=orgs)
