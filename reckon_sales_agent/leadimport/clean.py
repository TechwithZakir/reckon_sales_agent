"""Cleaning one imported row into a lead record, with plain-language warnings and errors (pure)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from reckon_sales_agent.campaigns import tags as tag_rules
from reckon_sales_agent.discovery.normalize import (
    normalize_domain,
    normalize_email,
    normalize_name,
    normalize_phone,
    normalize_space,
)
from reckon_sales_agent.leadimport import mapper

DEFAULT_COUNTRY = "880"
LIMITS = {"business_name": 140, "contact_name": 140, "industry": 140, "city": 140, "country": 140, "address": 500}

# Reasons, kept short and in plain language. The same words are used in the error file.
NO_NAME = "No company or person name"
NO_CONTACT = "No email, phone or website"
BAD_EMAIL = "Invalid email address"
BAD_PHONE = "Invalid phone number"
BAD_WEBSITE = "Invalid website"
BAD_NAME = "The name contains the sign < or >, which is not allowed"
# javascript:, data:, mailto: and the like are not web addresses (host:port is fine).
_SCHEME = re.compile(r"^[a-z][a-z0-9+.\-]*:(?!//|\d)", re.I)


@dataclass
class Lead:
    """One cleaned row. ``warnings`` are dropped values the row survives; ``error`` means the row is not usable."""

    row: int
    business_name: str = ""
    contact_name: str = ""
    email: str = ""
    phone: str = ""
    website: str = ""
    address: str = ""
    city: str = ""
    country: str = ""
    industry: str = ""
    tags: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def domain(self) -> str:
        return normalize_domain(self.website)

    @property
    def name_key(self) -> str:
        return normalize_name(self.business_name)

    def keys(self) -> list[tuple[str, str]]:
        """What identifies this lead: email, phone, website domain."""
        out = []
        if self.email:
            out.append(("e", self.email))
        if self.phone:
            out.append(("p", self.phone))
        if self.domain:
            out.append(("d", self.domain))
        return out

    def as_values(self) -> dict:
        return {"business_name": self.business_name, "contact_name": self.contact_name, "email": self.email,
                "phone": self.phone, "website": self.website, "address": self.address, "city": self.city,
                "country": self.country, "industry": self.industry}


def _clip(text, limit: int) -> str:
    return normalize_space(text)[:limit]


def _website(raw: str) -> str:
    """A tidy https address, or '' when the value is not a web address."""
    text = normalize_space(raw)
    if not text or " " in text or _SCHEME.match(text):
        return ""
    domain = normalize_domain(text)
    if not domain or "." not in domain:
        return ""
    return text[:140] if text.lower().startswith(("http://", "https://")) else f"https://{domain}"


def clean_row(row: list[str], mapping: list[str], number: int, default_country: str = DEFAULT_COUNTRY) -> Lead:
    cells = mapper.values(row, mapping)
    lead = Lead(row=number)
    first, last = normalize_space(cells.get("first_name")), normalize_space(cells.get("last_name"))
    lead.contact_name = _clip(cells.get("contact_name") or " ".join(p for p in (first, last) if p), LIMITS["contact_name"])
    lead.business_name = _clip(cells.get("business_name"), LIMITS["business_name"])
    for key in ("address", "city", "country", "industry"):
        setattr(lead, key, _clip(cells.get(key), LIMITS[key]))
    lead.tags = tag_rules.normalize(cells.get("tags"))
    raw_email, raw_phone, raw_site = (normalize_space(cells.get(k)) for k in ("email", "phone", "website"))
    if raw_email:
        lead.email = normalize_email(raw_email)
        if not lead.email:
            lead.warnings.append(BAD_EMAIL)
    if raw_phone:
        lead.phone = normalize_phone(raw_phone, default_country or DEFAULT_COUNTRY)
        if not lead.phone:
            lead.warnings.append(BAD_PHONE)
    if raw_site:
        lead.website = _website(raw_site)
        if not lead.website:
            lead.warnings.append(BAD_WEBSITE)
    if not lead.business_name:
        lead.business_name = lead.contact_name
    if not lead.business_name:
        lead.error = NO_NAME
    elif re.search(r"[<>]", lead.business_name + lead.contact_name):
        # A record with these signs cannot be saved later (Frappe refuses them in names), so say so now, not at Approve.
        lead.error = BAD_NAME
    elif not (lead.email or lead.phone or lead.website):
        # Say which value was wrong when there was one; otherwise there was simply nothing to reach them by.
        lead.error = lead.warnings[0] if lead.warnings else NO_CONTACT
    return lead
