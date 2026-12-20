"""Plain-language 'where this came from' lines for one prospect (pure)."""

from __future__ import annotations

SOURCE_TEXT = {
    "places_api": "the business listing", "onsite_jsonld": "the business's own website (structured data)",
    "onsite_contact_link": "a call or email link on the business's own website", "onsite_text": "text on the business's own website",
    "paid_provider": "a paid data provider", "directory": "a business directory", "search_snippet": "a web search result",
    "manual": "typed in by a person", "company_website": "the business's own website",
    # lead sources (the key a discovery search stored): plain names, not code names
    "brave_web_search": "a web search (Brave)", "brave_llm_context": "a web page found by search (Brave)",
    "brave_place_search": "a business listing (Brave Places)", "google_places_api": "a business listing (Google Places)",
    "serpapi_google_maps": "a business listing (Google Maps)", "scrapingdog_google_maps": "a business listing (Google Maps)",
    "scrapingbee_google_maps": "a business listing (Google Maps)", "apify_google_maps": "a business listing (Google Maps)",
    "permitted_directory": "a business directory", "manual_import": "a list your team imported", "fixture": "sample data",
}
FIELD_TEXT = {"website": "Website", "phone": "Phone", "email": "Email", "address": "Address", "category": "Business type",
              "social_links": "Social pages", "decision_maker_name": "Contact person", "decision_maker_title": "Contact's job title",
              "business_name": "Business name"}


def level(confidence) -> str:
    try:
        value = float(confidence)
    except (TypeError, ValueError):
        return "unknown"
    return "high" if value >= 0.75 else "medium" if value >= 0.5 else "low"


def explain_provenance(provenance: dict, current: dict | None = None) -> list[dict]:
    """One row per field: label, value, source text, confidence level and percent, and whether another value disagreed."""
    rows = []
    for name, entry in (provenance or {}).items():
        if not isinstance(entry, dict):
            continue
        source = str(entry.get("source") or "")
        has_conf = entry.get("confidence") not in (None, "")
        rows.append({
            "field": name, "label": FIELD_TEXT.get(name, name.replace("_", " ").capitalize()),
            "value": str(entry.get("value") or (current or {}).get(name) or "")[:300], "source": SOURCE_TEXT.get(source, source.replace("_", " ")),
            "source_url": str(entry.get("source_url") or "")[:300],
            "confidence": level(entry.get("confidence")) if has_conf else "unknown",
            "percent": round(float(entry["confidence"]) * 100) if has_conf else None,
            "verified": str(entry.get("verified") or ""), "conflict": bool(entry.get("conflict")),
            "other_value": str(entry.get("runner_up") or (entry.get("rival") or {}).get("value") or "")[:300],
            "restricted": bool(entry.get("retention_days")),
        })
    rows.sort(key=lambda r: (list(FIELD_TEXT).index(r["field"]) if r["field"] in FIELD_TEXT else 99, r["field"]))
    return rows
