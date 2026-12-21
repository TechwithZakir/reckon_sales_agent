"""Claude proposes search keywords, Bangla variants and B2B segments for a targeting profile."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from reckon_sales_agent.constants import USAGE_AI
from reckon_sales_agent.discovery.gazetteer import find_category
from reckon_sales_agent.discovery.targeting import (
    AI_PLAN_SCHEMA,
    clean_suggestions,
    market_country_code,
    market_country_label,
)
from reckon_sales_agent.providers.factory import get_llm
from reckon_sales_agent.providers.llm import UNTRUSTED_RULES, LLMError, untrusted
from reckon_sales_agent.usage import get_settings, remaining, reserve

SYSTEM = (
    "You plan B2B lead searches for a company selling in {country}. Propose short search "
    "phrases a business directory or maps search would match (2-5 words each), Bangla "
    "equivalents where businesses there commonly use them (leave the Bangla list empty "
    "outside Bangladesh), buyer segments, related industries, and words that would rule a "
    "business out. Stay within the seller's offer and the target profile; do not invent "
    "facts about specific companies. " + UNTRUSTED_RULES
)


def known_keywords(profile_doc) -> str:
    """Keyword sets we already hold for the categories this profile's keywords belong to (a hint, not a limit)."""
    lines = []
    for term in (profile_doc.get("keywords") or "").splitlines()[:10]:
        cat = find_category(term)
        if cat:
            lines.append(f"{cat.label}: " + ", ".join(cat.keywords + cat.keywords_bn))
    return "\n".join(dict.fromkeys(lines))


def suggest(profile_doc, *, raise_errors: bool = True) -> dict | None:
    """Ask Claude for suggestions; store them on the profile and return them."""
    llm = get_llm(profile_doc.company, "research")
    if not llm:
        if raise_errors:
            frappe.throw(_("Enable AI in Sales Agent Settings (and ask your provider to enable it) first."))
        return None
    if remaining(profile_doc.company, USAGE_AI) <= 0:
        if raise_errors:
            frappe.throw(_("Monthly AI limit reached."))
        return None
    reserve(profile_doc.company, USAGE_AI, 1, profile_doc)
    frappe.db.commit()  # no open transaction while waiting on the model
    settings = get_settings(profile_doc.company)
    brief = "\n".join(
        f"{label}: {profile_doc.get(field) or '-'}"
        for label, field in (("Market", "market"), ("Company size", "company_size"), ("Industries", "industries"),
                             ("B2B segments", "b2b_segments"), ("Keywords", "keywords"),
                             ("Interests / needs", "interests"), ("Exclude", "exclude_keywords"))
    )
    data = profile_doc.as_dict()
    country = market_country_label(data)
    places = ", ".join(filter(None, (row.city for row in profile_doc.locations))) or country
    seller = settings.company_profile
    business = frappe.db.get_value("Sales Business Profile", {"company": profile_doc.company},
                                   ["what_we_sell", "products", "problems_solved"], as_dict=True)
    if business and (business.what_we_sell or business.products):
        seller = "\n".join(filter(None, (business.what_we_sell, business.products, business.problems_solved, seller)))
    try:
        data = llm.complete_json(
            SYSTEM.format(country=country),
            untrusted("seller profile", f"Seller offers: {seller or 'not described'}")
            + "\n" + untrusted("target profile", f"{brief}\nLocations: {places}\n"
                                f"Market country code: {market_country_code(data) or 'unknown'}")
            + ("\n" + untrusted("known keyword sets", known_keywords(profile_doc))
               if known_keywords(profile_doc) else ""),
            AI_PLAN_SCHEMA,
        )
    except LLMError as exc:
        if raise_errors:
            frappe.throw(str(exc))
        return None
    suggestions = clean_suggestions(data)
    profile_doc.db_set({"ai_suggestions": json.dumps(suggestions, ensure_ascii=False, indent=1),
                        "ai_suggested_on": now_datetime()})
    return suggestions
