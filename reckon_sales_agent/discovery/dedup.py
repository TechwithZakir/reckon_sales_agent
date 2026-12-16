"""Staged, explainable duplicate detection within one Company.

Exact stages (a match here is the same business; the runner folds the new record into it):

1. Same source and source reference.
2. Same normalised website domain.
3. Same normalised phone number.
4. Same normalised name in the same city.

Fuzzy stage (never merged by the system; flagged for a person with a confidence and reasons): ``find_candidates``
looks in blocking buckets (domain, phone, name words, address words) and scores the candidates with
``discovery.entity``. Every lookup filters on the Company.
"""

from __future__ import annotations

import frappe

from reckon_sales_agent.discovery import entity
from reckon_sales_agent.discovery.normalize import (
    normalize_domain,
    normalize_name,
    normalize_phone,
)

FUZZY_THRESHOLD = entity.FLAG_THRESHOLD
ENTITY_FIELDS = ["name", "business_name", "city", "address", "website", "domain", "phone", "normalized_phone",
                 "source_connector", "external_id", "review_status"]
PER_QUERY = 200        # rows one blocking query may return
CITY_POOL = 1500       # fallback pool: same-city rows, newest first (catches Bangla vs English spellings)


def phone_exact_match(fields: dict, rows: list[dict]) -> str | None:
    """Name of the first row that shares the phone AND is the same business by ``entity.score_pair`` (pure)."""
    for row in rows:
        if entity.score_pair(fields, row).level == entity.EXACT:
            return row["name"]
    return None


def find_duplicate(company: str, source_connector: str | None, external_id: str | None, fields: dict):
    """(prospect name, reason) of an existing match, or (None, None)."""
    base = {"company": company, "review_status": ["!=", "Merged"]}
    if source_connector and external_id:
        name = frappe.db.get_value("Sales Prospect", {**base, "source_connector": source_connector,
                                                      "external_id": external_id})
        if name:
            return name, "source reference"
    domain = normalize_domain(fields.get("website"))
    if domain:
        name = frappe.db.get_value("Sales Prospect", {**base, "domain": domain})
        if name:
            return name, "website domain"
    phone = normalize_phone(fields.get("phone"))
    if phone:
        # A shared phone is not enough on its own: a switchboard or a shared mobile serves different businesses.
        rows = frappe.get_all("Sales Prospect", filters={**base, "normalized_phone": phone}, fields=ENTITY_FIELDS, limit=20)
        name = phone_exact_match(fields, rows)
        if name:
            return name, "phone number"
    normalized = normalize_name(fields.get("business_name"))
    if normalized:
        filters = {**base, "normalized_name": normalized}
        if fields.get("city"):
            filters["city"] = fields["city"]
        name = frappe.db.get_value("Sales Prospect", filters)
        if name:
            return name, "name and city"
    return None, None


def candidate_pool(company: str, fields: dict) -> list[dict]:
    """Rows of this Company that share a blocking bucket with ``fields`` (merged records excluded)."""
    base = {"company": company, "review_status": ["!=", "Merged"]}
    queries: list[dict] = []
    domain = normalize_domain(fields.get("website"))
    if domain:
        queries.append({"domain": domain})
    phone = normalize_phone(fields.get("phone"))
    if phone:
        queries.append({"normalized_phone": ["like", f"%{phone[-8:]}"]})
    normalized = normalize_name(fields.get("business_name"))
    if normalized:
        queries.append({"normalized_name": normalized})
        for word in sorted(set(normalized.split()), key=len, reverse=True)[:3]:
            if len(word) >= 3:
                queries.append({"normalized_name": ["like", f"%{_like(word)}%"]})
    address_words = sorted((w for w in entity.address_tokens(fields.get("address")) if not w.isdigit() and len(w) >= 4),
                           key=len, reverse=True)
    if address_words and fields.get("address"):
        raw = max(normalize_name(fields["address"]).split() or [""], key=len)
        if len(raw) >= 4:
            queries.append({"address": ["like", f"%{_like(raw)}%"]})
    pool: dict[str, dict] = {}
    for extra in queries:
        for row in frappe.get_all("Sales Prospect", filters={**base, **extra}, fields=ENTITY_FIELDS, limit=PER_QUERY):
            pool.setdefault(row["name"], row)
    if fields.get("city"):
        for row in frappe.get_all("Sales Prospect", filters={**base, "city": fields["city"]}, fields=ENTITY_FIELDS,
                                  order_by="modified desc", limit=CITY_POOL):
            pool.setdefault(row["name"], row)
    return list(pool.values())


def _like(word: str) -> str:
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def find_candidates(company: str, fields: dict, exclude: str | None = None, min_confidence: float | None = None,
                    limit: int = 10) -> list[entity.Candidate]:
    """Likely duplicates of ``fields`` in this Company, best first, each with a confidence and reasons."""
    if not fields.get("business_name"):
        return []
    pool = candidate_pool(company, fields)
    return entity.rank_candidates(fields, pool, exclude=exclude, limit=limit,
                                  min_confidence=FUZZY_THRESHOLD if min_confidence is None else min_confidence)


def find_possible_duplicate(company: str, fields: dict) -> str | None:
    """Closest likely duplicate, for the review queue. Flag only: it is never merged automatically."""
    found = find_candidates(company, fields, limit=1)
    return found[0].name if found else None
