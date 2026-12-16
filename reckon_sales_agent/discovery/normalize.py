"""Normalisation, source policy and duplicate fingerprints (pure: no Frappe imports)."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher
from urllib.parse import urlsplit

# Suffixes that do not distinguish one business from another.
NAME_NOISE = {
    "ltd", "limited", "pvt", "private", "plc", "co", "company", "inc", "llc", "corp",
    "corporation", "the", "and", "&", "bd", "bangladesh", "enterprise", "enterprises",
}

# Fields a prospect can carry; anything else from a connector is dropped.
PROSPECT_FIELDS = (
    "business_name", "industry", "website", "email", "phone", "address", "city", "country",
    "rating", "review_count",
)


def normalize_space(value) -> str:
    return " ".join(str(value or "").split())


def normalize_name(name: str | None) -> str:
    text = unicodedata.normalize("NFKC", normalize_space(name)).lower()
    text = re.sub(r"[^\w\s&]", " ", text)
    words = [w for w in text.split() if w not in NAME_NOISE]
    return " ".join(words)


# Platforms: the host and every subdomain (m., web., l., bd. ...) say nothing about which business it is.
PLATFORM_HOSTS = {"facebook.com", "fb.com", "fb.me", "instagram.com", "linkedin.com", "google.com", "goo.gl",
                  "bit.ly", "wa.me", "youtube.com", "youtu.be", "twitter.com", "x.com", "t.co", "tiktok.com",
                  "linktr.ee", "g.page", "maps.app.goo.gl", "pinterest.com", "t.me", "messenger.com"}
PLATFORM_SUFFIXES = tuple("." + h for h in PLATFORM_HOSTS)
# Marketplaces and site builders: the bare host is shared by many businesses; a subdomain (shop.wixsite.com) is one.
SHARED_ROOT_HOSTS = {"daraz.com.bd", "daraz.com", "wixsite.com", "wordpress.com", "blogspot.com", "sites.google.com",
                     "business.site", "myshopify.com", "weebly.com", "amazon.com", "ebay.com", "alibaba.com",
                     "aliexpress.com", "olx.com.bd", "bikroy.com", "github.io", "netlify.app", "vercel.app"}


def normalize_domain(url_or_domain: str | None) -> str:
    value = normalize_space(url_or_domain).lower()
    if not value:
        return ""
    if "://" not in value:
        value = "http://" + value
    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        return ""
    host = host.strip(".")
    while host.startswith("www."):
        host = host[4:]
    if not host or host == "www" or not re.fullmatch(r"[^\s/@:]+", host):
        return ""
    # Social and directory hosts identify a platform, not the business.
    if host in PLATFORM_HOSTS or host.endswith(PLATFORM_SUFFIXES) or host in SHARED_ROOT_HOSTS:
        return ""
    return host


# Calling codes by country name or ISO code (lower case). Bangladesh first; add markets as campaigns need them.
COUNTRY_CALLING_CODES = {
    "bangladesh": "880", "bd": "880", "india": "91", "in": "91", "pakistan": "92", "pk": "92",
    "sri lanka": "94", "lk": "94", "nepal": "977", "np": "977", "united states": "1", "usa": "1", "us": "1",
    "canada": "1", "ca": "1", "united kingdom": "44", "uk": "44", "gb": "44", "uae": "971", "ae": "971",
    "united arab emirates": "971", "saudi arabia": "966", "sa": "966", "singapore": "65", "sg": "65",
    "malaysia": "60", "my": "60", "australia": "61", "au": "61", "germany": "49", "de": "49",
    "france": "33", "fr": "33", "qatar": "974", "qa": "974", "kuwait": "965", "kw": "965",
}
# National number length (digits after the country code) accepted for a plausible number, per code.
NATIONAL_LENGTHS = {"880": (8, 10), "91": (10, 10), "92": (10, 10), "94": (9, 9), "977": (8, 10),
                    "1": (10, 10), "44": (9, 10), "971": (8, 9), "966": (8, 9), "65": (8, 8), "60": (7, 10),
                    "61": (9, 9), "49": (7, 12), "33": (9, 9), "974": (8, 8), "965": (8, 8)}


def calling_code(country: str | None, fallback: str = "880") -> str:
    """Calling code (digits) for a country name, ISO code or code like '+880'; ``fallback`` when unknown."""
    text = normalize_space(country).lower().lstrip("+")
    if text.isdigit() and text in set(COUNTRY_CALLING_CODES.values()):
        return text
    return COUNTRY_CALLING_CODES.get(text, fallback)


_BN_DIGIT_TABLE = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def normalize_phone(phone: str | None, default_country: str = "880") -> str:
    """E.164-style digits: '01711-123456' -> '+8801711123456'.

    ``default_country`` is the country of the campaign market, as a calling code ('880') or a name/ISO code
    ('Bangladesh', 'IN'); it tells us how to read a number written without a country code. A number with
    '+' or '00' in front is already international and is never reinterpreted.
    """
    raw = str(phone or "").strip().translate(_BN_DIGIT_TABLE)
    raw = re.split(r"[,;|\n/]|\b(?:ext|extn|x)\b\.?", raw, maxsplit=1, flags=re.I)[0].strip()  # first number; no extension
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    code = calling_code(default_country, "880")
    if raw.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0") and code != "1":
        digits = code + digits[1:]  # national trunk prefix
    elif code == "880":
        if len(digits) == 10 and digits.startswith("1"):
            digits = "880" + digits
    elif not digits.startswith(code):
        low, high = NATIONAL_LENGTHS.get(code, (7, 11))
        if low <= len(digits) <= high:
            digits = code + digits
    if len(digits) < 8 or len(digits) > 15:
        return ""
    return "+" + digits


def phone_status(phone: str | None, default_country: str = "880") -> str:
    """Plain-language check of one number, for the review queue.

    'Mobile', 'Landline', 'Valid' (plausible, type unknown), 'Check number' or '' when there is no number.
    """
    if not normalize_space(phone):
        return ""
    number = normalize_phone(phone, default_country)
    if not number:
        return "Check number"
    digits = number[1:]
    if digits.startswith("880"):
        national = digits[3:]
        if re.fullmatch(r"1[3-9]\d{8}", national):
            return "Mobile"
        if re.fullmatch(r"[2-9]\d{7,9}", national):
            return "Landline"
        return "Check number"
    for code in sorted(set(NATIONAL_LENGTHS), key=len, reverse=True):
        if digits.startswith(code):
            low, high = NATIONAL_LENGTHS[code]
            return "Valid" if low <= len(digits) - len(code) <= high else "Check number"
    return "Valid"


ROLE_LOCALS = {"info", "contact", "hello", "sales", "support", "office", "admin", "enquiry", "inquiry", "mail",
               "help", "service", "marketing", "business", "hr", "accounts", "billing"}
FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com",
             "proton.me", "protonmail.com", "ymail.com"}


def email_status(email: str | None, website: str | None = None) -> str:
    """'Company address', 'Role address', 'Free mailbox', 'Invalid' or '' when there is none."""
    value = normalize_space(email)
    if not value:
        return ""
    clean = normalize_email(value)
    if not clean:
        return "Invalid"
    local, _, domain = clean.partition("@")
    if domain in FREE_MAIL:
        return "Free mailbox"
    site = normalize_domain(website)
    on_site = bool(site) and (domain == site or domain.endswith("." + site) or site.endswith("." + domain))
    if local in ROLE_LOCALS:
        return "Role address" + (" (company)" if on_site else "")
    return "Company address" if on_site else "Other domain"


def normalize_email(email: str | None) -> str:
    value = normalize_space(email).lower().removeprefix("mailto:")
    local, at, domain = value.rpartition("@")
    value = f"{local}{at}{domain.rstrip('.')}"
    return value if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", value) else ""


def mask(value: str) -> str:
    """For lists and logs: 'sales@acme.com' -> 's***@acme.com', '+88017...' -> '+880******56'."""
    if "@" in value:
        local, _, domain = value.partition("@")
        return f"{local[:1]}***@{domain}"
    return value[:4] + "*" * max(len(value) - 6, 0) + value[-2:] if len(value) > 6 else "***"


def value_hash(entry_type: str, value: str) -> str:
    normal = {
        "Email": normalize_email,
        "Phone": normalize_phone,
        "Domain": normalize_domain,
    }[entry_type](value)
    return hashlib.sha256(f"{entry_type}:{normal}".encode()).hexdigest() if normal else ""


def fingerprint(record: dict) -> str:
    """Stable key for exact duplicate checks: domain, else phone, else name+city."""
    domain = normalize_domain(record.get("website"))
    if domain:
        return f"domain:{domain}"
    phone = normalize_phone(record.get("phone"))
    if phone:
        return f"phone:{phone}"
    return f"name:{normalize_name(record.get('business_name'))}|{normalize_name(record.get('city'))}"


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, normalize_name(a), normalize_name(b)).ratio()


def apply_field_policy(fields: dict, policy: dict, retrieved_at: str, source: str, today: date) -> tuple[dict, dict, date | None]:
    """Keep only fields the source lets us store; return (fields, provenance, retention_until).

    ``policy`` maps field -> {"persist": bool, "retention_days": int|None,
    "attribution": str|None}. A field without a policy entry is not stored:
    the policy must opt fields in, so a new connector field fails closed.
    """
    kept: dict = {}
    provenance: dict = {}
    retention_until: date | None = None
    for field in PROSPECT_FIELDS:
        value = normalize_space(fields.get(field))
        if not value:
            continue
        rule = policy.get(field) or {}
        if not rule.get("persist"):
            continue
        kept[field] = value
        days = rule.get("retention_days")
        provenance[field] = {
            "source": source,
            "retrieved_at": retrieved_at,
            "retention_days": days,
            "attribution": rule.get("attribution"),
        }
        if days:
            expiry = today + timedelta(days=int(days))
            retention_until = min(retention_until, expiry) if retention_until else expiry
    return kept, provenance, retention_until


URL_FIELDS = {"website", "source_url"}


def fit_length(value: str, limit: int, url: bool = False) -> str | None:
    """Fit text into a column of ``limit`` characters; a URL that does not fit is dropped."""
    if len(value) <= limit:
        return value
    return None if url else value[:limit].rstrip()
