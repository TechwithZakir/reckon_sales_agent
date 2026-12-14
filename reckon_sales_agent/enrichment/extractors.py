"""Pure extraction helpers the research parser can adopt later (no network, no Frappe)."""

from __future__ import annotations

import json
import re
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

from reckon_sales_agent.discovery.normalize import normalize_phone

_JSONLD = re.compile(r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.I | re.S)
_HREF = re.compile(r"""href\s*=\s*["'](tel|mailto):([^"'>]+)["']""", re.I)
MAX_SITEMAP_URLS = 200
CONTACT_WORDS = ("contact", "about", "team", "leadership", "management", "যোগাযোগ")


def jsonld_nodes(html: str) -> list[dict]:
    """All JSON-LD dict nodes (flattening @graph and lists). Malformed blocks are skipped."""
    nodes: list[dict] = []
    for block in _JSONLD.findall(html or ""):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                stack.extend(item.get("@graph") or [])
                nodes.append(item)
    return nodes


def _text(value) -> str:
    if isinstance(value, dict):
        value = value.get("name") or ""
    return " ".join(str(value or "").split())


def jsonld_business(html: str) -> dict:
    """{name, phone, email, address, category, website, social_links, people:[{name,title}]} from the first
    business-like node; absent things are empty."""
    out = {"name": "", "phone": "", "email": "", "address": "", "category": "", "website": "",
           "social_links": [], "people": []}
    for node in jsonld_nodes(html):
        types = node.get("@type")
        types = {str(t).lower() for t in (types if isinstance(types, list) else [types])}
        if types & {"person"}:
            name = _text(node.get("name"))
            if name:
                out["people"].append({"name": name, "title": _text(node.get("jobTitle"))})
            continue
        if not types & {"organization", "localbusiness", "corporation", "store", "wholesalestore", "restaurant"} \
                or out["name"]:
            continue
        out["name"] = _text(node.get("name"))
        out["phone"] = _text(node.get("telephone"))
        out["email"] = _text(node.get("email")).removeprefix("mailto:")
        out["website"] = _text(node.get("url"))
        out["category"] = _text(node.get("additionalType") or node.get("description"))[:120]
        address = node.get("address")
        if isinstance(address, dict):
            parts = [address.get(k) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode",
                                              "addressCountry")]
            out["address"] = ", ".join(_text(p) for p in parts if _text(p))
        else:
            out["address"] = _text(address)
        same = node.get("sameAs")
        out["social_links"] = [s for s in (same if isinstance(same, list) else [same]) if isinstance(s, str)]
        for emp in (node.get("employee") or node.get("founder") or []) if not isinstance(
                node.get("employee") or node.get("founder"), dict) else [node.get("employee") or node.get("founder")]:
            if isinstance(emp, dict) and _text(emp.get("name")):
                out["people"].append({"name": _text(emp.get("name")), "title": _text(emp.get("jobTitle"))})
    return out


def tel_links(html: str, default_country: str = "880") -> list[str]:
    """E.164 numbers behind tel: links, in page order, de-duplicated."""
    seen: list[str] = []
    for scheme, target in _HREF.findall(html or ""):
        if scheme.lower() != "tel":
            continue
        number = normalize_phone(unquote(target).split("?")[0], default_country)
        if number and number not in seen:
            seen.append(number)
    return seen


def mailto_links(html: str) -> list[str]:
    seen: list[str] = []
    for scheme, target in _HREF.findall(html or ""):
        if scheme.lower() != "mailto":
            continue
        address = unquote(target).split("?")[0].strip().lower()
        if "@" in address and address not in seen:
            seen.append(address)
    return seen


def sitemap_urls(xml: str, base_url: str = "", limit: int = MAX_SITEMAP_URLS) -> list[str]:
    """<loc> entries of a sitemap or sitemap index, same host as base_url only, capped. Entity-free parsing:
    a document with a DOCTYPE/ENTITY is refused (billion-laughs safety)."""
    if not xml or "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
        return []
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return []
    host = (urlsplit(base_url).hostname or "").lower()
    urls: list[str] = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "loc" or not (element.text or "").strip():
            continue
        url = urljoin(base_url, element.text.strip())
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or (host and (parts.hostname or "").lower() != host):
            continue
        if url not in urls:
            urls.append(url)
        if len(urls) >= limit:
            break
    return urls


def contact_pages(urls: list[str], limit: int = 3) -> list[str]:
    """The sitemap URLs most likely to hold contact details or people."""
    scored = []
    for url in urls:
        path = urlsplit(url).path.lower()
        for rank, word in enumerate(CONTACT_WORDS):
            if word in path:
                scored.append((rank, len(path), url))
                break
    return [u for _r, _l, u in sorted(scored)][:limit]
