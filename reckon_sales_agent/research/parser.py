"""Turn untrusted HTML into plain text and contact details (pure: no Frappe imports).

Scripts, styles, forms and hidden elements are dropped; nothing is executed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from reckon_sales_agent.research.extract import EMAIL_RE, PHONE_RE, extract_contacts, jsonld_items  # noqa: F401

MAX_TEXT = 20_000
INTERESTING_PATHS = ("about", "contact", "service", "product", "company", "career", "job", "team",
                     "আমাদের", "যোগাযোগ")


@dataclass
class ParsedPage:
    url: str
    title: str = ""
    description: str = ""
    text: str = ""
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    internal_links: list[str] = field(default_factory=list)
    social_profiles: list[str] = field(default_factory=list)
    whatsapp: list[str] = field(default_factory=list)  # numbers behind wa.me click-to-chat links
    organisation: str = ""  # business name given in schema.org JSON-LD, if any


def parse_html(html: str, url: str, default_country: str = "880") -> ParsedPage:
    soup = BeautifulSoup(html or "", "html.parser")
    structured = jsonld_items(soup)  # read before scripts are dropped below
    for tag in soup(["script", "style", "noscript", "template", "iframe", "svg", "form", "object", "embed"]):
        tag.decompose()
    for tag in soup.select('[hidden], [aria-hidden="true"], [style*="display:none"], [style*="display: none"]'):
        tag.decompose()
    page = ParsedPage(url=url)
    page.title = " ".join((soup.title.string or "").split())[:200] if soup.title and soup.title.string else ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        page.description = " ".join(meta["content"].split())[:500]
    text = " ".join(soup.get_text(" ").split())
    page.text = text[:MAX_TEXT]

    contacts = extract_contacts(soup, text, url, default_country, jsonld=structured)
    page.emails = contacts.emails
    page.phones = contacts.phones
    page.whatsapp = contacts.whatsapp
    page.organisation = next((o["name"] for o in contacts.organisations if o["name"]), "")

    base_host = (urlsplit(url).hostname or "").lower()
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        target = urljoin(url, anchor["href"]).split("#")[0]
        parts = urlsplit(target)
        if parts.scheme in ("http", "https") and (parts.hostname or "").lower() == base_host:
            path = parts.path.lower()
            if any(word in path for word in INTERESTING_PATHS) and target not in links:
                links.append(target)
    page.internal_links = links[:20]
    page.social_profiles = [link for _network, link in contacts.social]
    return page
