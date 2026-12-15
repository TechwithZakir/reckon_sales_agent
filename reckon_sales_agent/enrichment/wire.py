"""Turn what the research crawl found into enrichment observations (pure: no Frappe, no network)."""

from __future__ import annotations

from datetime import datetime

from reckon_sales_agent.enrichment.contract import FieldValue

MAX_PER_FIELD = 5


def observations_from_pages(pages, *, best_email: str = "", now: datetime | None = None) -> list[FieldValue]:
    """Values printed on the business's own pages. ``best_email`` is the already-ranked address, if any."""
    out: list[FieldValue] = []
    seen: set[tuple[str, str]] = set()

    def add(field: str, value: str, url: str, source: str, method: str) -> None:
        value = (value or "").strip()
        key = (field, value.casefold())
        if not value or key in seen:
            return
        seen.add(key)
        out.append(FieldValue(field, value[:300], source, url, now, method))

    for page in pages or []:
        url = getattr(page, "url", "") or ""
        for phone in list(getattr(page, "phones", []) or [])[:MAX_PER_FIELD]:
            add("phone", phone, url, "onsite_text", "page_text")
        for email in list(getattr(page, "emails", []) or [])[:MAX_PER_FIELD]:
            add("email", email, url, "onsite_text", "page_text")
        for link in list(getattr(page, "social_profiles", []) or [])[:MAX_PER_FIELD]:
            add("social_links", link, url, "onsite_text", "page_link")
    if best_email:
        add("email", best_email, "", "onsite_text", "ranked")
    return out
