"""Classify a prospect for data-protection purposes (pure: no Frappe imports)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from reckon_sales_agent.dataprotection.policy import Policy

PERSONAL_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "ymail.com", "hotmail.com", "outlook.com",
    "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "mail.com",
    "gmx.com", "yandex.com", "rocketmail.com"})
# calling code -> country name. Only what the sales agent sees often; unknown codes give an empty country.
CALLING_CODES = {"+880": "Bangladesh", "+91": "India", "+92": "Pakistan", "+977": "Nepal", "+94": "Sri Lanka",
                 "+44": "United Kingdom", "+1": "United States", "+971": "United Arab Emirates", "+65": "Singapore",
                 "+60": "Malaysia", "+49": "Germany", "+33": "France"}
_PERSON_PREFIX = re.compile(r"^(mr|mrs|ms|md|mohammad|muhammad|mohd|dr|engr|prof)\.?\s", re.I)


@dataclass
class Classification:
    contact_type: str = "business"  # business | sole_trader | unknown
    country: str = ""
    basis: str = "legitimate_interest"
    in_scope: bool = True
    needs_review: bool = False
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"contact_type": self.contact_type, "country": self.country, "basis": self.basis,
                "in_scope": self.in_scope, "needs_review": self.needs_review, "reasons": list(self.reasons)}


def country_of(prospect: dict) -> str:
    """The stated country, else the one the phone number or address points to, else empty."""
    stated = str(prospect.get("country") or "").strip()
    if stated:
        return stated
    phone = re.sub(r"[^\d+]", "", str(prospect.get("phone") or ""))
    if phone.startswith("+"):
        for code in sorted(CALLING_CODES, key=len, reverse=True):
            if phone.startswith(code):
                return CALLING_CODES[code]
    address = str(prospect.get("address") or "").lower()
    for name in set(CALLING_CODES.values()):
        if name.lower() in address:
            return name
    return ""


def _domain(value: str) -> str:
    value = str(value or "").strip().lower()
    value = re.sub(r"^https?://", "", value).split("/")[0]
    return value[4:] if value.startswith("www.") else value


def classify(prospect: dict, policy: Policy) -> Classification:
    reasons: list[str] = []
    email = str(prospect.get("email") or "").strip().lower()
    email_domain = email.split("@")[-1] if "@" in email else ""
    site = _domain(prospect.get("website"))
    name = str(prospect.get("business_name") or "").strip()
    contact = str(prospect.get("contact_name") or "").strip()

    signals = 0
    if email_domain in PERSONAL_EMAIL_DOMAINS and email_domain != site:
        signals += 1
        reasons.append("The email is on a personal mail service, not a company domain.")
    if contact and name and contact.lower() == name.lower():
        signals += 1
        reasons.append("The business name is the same as a person's name.")
    elif name and _PERSON_PREFIX.match(name):
        signals += 1
        reasons.append("The business name starts like a person's name.")
    if not site and not email_domain:
        reasons.append("No website or email to tell a company from a person.")
    contact_type = "sole_trader" if signals else ("unknown" if not site and not email_domain else "business")

    country = country_of(prospect)
    in_scope = policy.in_scope(country) if country else True
    if not country:
        reasons.append("The country could not be worked out.")
    elif not in_scope:
        reasons.append(f"{country} is not one of the countries this company chose to contact.")

    needs_review = (contact_type == "sole_trader" and policy.sole_trader_route != "allow") or not country or not in_scope
    return Classification(contact_type=contact_type, country=country, basis=policy.basis_for(country),
                          in_scope=in_scope, needs_review=needs_review, reasons=reasons)
