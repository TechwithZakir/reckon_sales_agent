"""Google Places API (New) Text Search connector.

Uses only the official, documented API with the vendor's API key. Google Maps
Platform terms restrict caching and reuse of Places content, so the default
policy keeps the Place ID indefinitely (Google allows storing it) and every
other Places field only for the configured retention window. Prospects keep
their name and website beyond that only once our own website research has
re-established them from the company's site.

Scraping Google Maps web pages is deliberately not implemented.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

from reckon_sales_agent.connectors.base import (
    ConnectorError,
    ConnectorNotPermitted,
    DiscoveryQuery,
    SourceRecord,
)

ENDPOINT = "https://places.googleapis.com/v1/places:searchText"

# Field masks by purpose. Google bills a call at the highest tier among the requested fields.
_IDS_FIELDS = ("places.id",)
_PRO_FIELDS = ("places.displayName", "places.formattedAddress", "places.location",
               "places.primaryTypeDisplayName", "places.addressComponents", "places.googleMapsUri")
_ENTERPRISE_FIELDS = ("places.websiteUri", "places.nationalPhoneNumber", "places.internationalPhoneNumber",
                      "places.rating", "places.userRatingCount")
FIELD_MASKS = {
    "ids": ",".join(_IDS_FIELDS + ("nextPageToken",)),                                   # free tier
    "discovery": ",".join(_IDS_FIELDS + _PRO_FIELDS + ("nextPageToken",)),               # Pro tier
    "full": ",".join(_IDS_FIELDS + _PRO_FIELDS + _ENTERPRISE_FIELDS + ("nextPageToken",)),
}
DEFAULT_PURPOSE = "full"  # the historic behaviour: website, phone and rating included (Enterprise tier)
FIELD_MASK = FIELD_MASKS[DEFAULT_PURPOSE]
PAGE_SIZE = 20
MAX_RESULTS_PER_QUERY = 60  # Google returns at most three pages of 20 for one text query
DEFAULT_REGION = "BD"
ATTRIBUTION = "Google Maps"

# List prices in USD per 1,000 billable calls and the free monthly allowance per tier, read from Google's pricing
# page on PRICING_DATE. Re-read the page before trusting an estimate much later than this date.
PRICING_DATE = "2026-12-14"
PRICE_PER_1000 = {"ids": 0.0, "pro": 32.0, "enterprise": 35.0}
FREE_PER_MONTH = {"ids": None, "pro": 5000, "enterprise": 1000}  # None: IDs-only calls are never billed


def field_tier(fields) -> str:
    """Billing tier of a field mask (a purpose name or a list of mask entries): ids, pro or enterprise."""
    if isinstance(fields, str):
        fields = FIELD_MASKS.get(fields, fields).split(",")
    names = {f if f.startswith("places.") else f"places.{f}" for f in fields if f and f != "nextPageToken"}
    if names & set(_ENTERPRISE_FIELDS):
        return "enterprise"
    if names - set(_IDS_FIELDS):
        return "pro"
    return "ids"


@dataclass(frozen=True)
class CostEstimate:
    tier: str
    calls: int
    billable_calls: int
    usd: float
    pricing_date: str = PRICING_DATE
    note: str = "Upper estimate at list price: assumes every page is full."


def calls_for(max_results) -> int:
    """Text Search calls needed for one query (20 results per page, at most 60 results)."""
    wanted = max(1, min(int(max_results or 1), MAX_RESULTS_PER_QUERY))
    return -(-wanted // PAGE_SIZE)


def estimate_cost(queries, fields=DEFAULT_PURPOSE, used_this_month: int = 0) -> CostEstimate:
    """Expected billable calls and USD at list price for a set of queries.

    ``queries`` holds DiscoveryQuery objects (or plain max_results numbers); ``fields`` is a purpose name or a list of
    field-mask entries. ``used_this_month`` is how many calls of this tier the platform already used this month, so the
    free allowance is not counted twice.
    """
    tier = field_tier(fields)
    calls = sum(calls_for(getattr(q, "max_results", q)) for q in queries)
    free = FREE_PER_MONTH[tier]
    if free is None:
        billable = 0
    else:
        billable = max(0, calls - max(0, free - max(0, int(used_this_month))))
    return CostEstimate(tier=tier, calls=calls, billable_calls=billable,
                        usd=round(billable * PRICE_PER_1000[tier] / 1000, 2))


def _rect(bounds) -> dict | None:
    """A rectangle from {low:{lat,lng}, high:{lat,lng}} or {south,west,north,east}; None when unusable."""
    try:
        if "low" in bounds:
            low = {"latitude": float(bounds["low"]["lat"]), "longitude": float(bounds["low"]["lng"])}
            high = {"latitude": float(bounds["high"]["lat"]), "longitude": float(bounds["high"]["lng"])}
        else:
            low = {"latitude": float(bounds["south"]), "longitude": float(bounds["west"])}
            high = {"latitude": float(bounds["north"]), "longitude": float(bounds["east"])}
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= low["latitude"] <= high["latitude"] <= 90) or not all(
            -180 <= v["longitude"] <= 180 for v in (low, high)):
        return None
    return {"rectangle": {"low": low, "high": high}}


class GooglePlacesConnector:
    source_key = "google_places_api"

    def __init__(self, api_key: str | None, *, enabled: bool, terms_reviewed: bool,
                 retention_days: int = 30, session=None, timeout: int = 15):
        self.api_key = api_key
        self.enabled = enabled
        self.terms_reviewed = terms_reviewed
        self.retention_days = max(int(retention_days or 30), 1)
        self.session = session or requests.Session()
        self.timeout = timeout

    def capabilities(self) -> dict:
        return {"live": True, "network": True, "official_api": True, "max_page_size": PAGE_SIZE,
                "max_results_per_query": MAX_RESULTS_PER_QUERY}

    def default_field_policy(self) -> dict:
        restricted = {"persist": True, "retention_days": self.retention_days, "crm_sync": False,
                      "attribution": ATTRIBUTION}
        return {
            "business_name": restricted,
            "industry": restricted,
            "website": restricted,
            "phone": restricted,
            "address": restricted,
            "city": restricted,
            "country": restricted,
            "rating": restricted,
            "review_count": restricted,
        }

    def validate_configuration(self) -> None:
        if not self.enabled:
            raise ConnectorNotPermitted("The Google Places connector is disabled by the platform vendor.")
        if not self.terms_reviewed:
            raise ConnectorNotPermitted("Google Maps Platform terms have not been marked as reviewed.")
        if not self.api_key:
            raise ConnectorNotPermitted("No Google Places API key is configured.")

    def discover(self, query: DiscoveryQuery) -> Iterable[SourceRecord]:
        """Yield places for one query.

        ``query.filters`` may hold: ``purpose`` (ids|discovery|full, default full), ``region_code`` (two letters,
        default BD), ``bounds`` (a rectangle, so a city can be tiled) with ``bounds_mode`` restrict (default) or bias.
        Google returns at most 60 results per query; asking for more is cut to 60 and the last record says so.
        """
        self.validate_configuration()
        filters = query.filters or {}
        purpose = filters.get("purpose") if filters.get("purpose") in FIELD_MASKS else DEFAULT_PURPOSE
        region = str(filters.get("region_code") or DEFAULT_REGION).upper()
        if len(region) != 2 or not region.isalpha():
            region = DEFAULT_REGION
        base = {"textQuery": query.query_text, "pageSize": PAGE_SIZE, "regionCode": region}
        rect = _rect(filters["bounds"]) if isinstance(filters.get("bounds"), dict) else None
        if rect:
            base["locationBias" if filters.get("bounds_mode") == "bias" else "locationRestriction"] = rect
        wanted = max(int(query.max_results or 0), 0)
        limit = min(wanted, MAX_RESULTS_PER_QUERY)
        capped = wanted > MAX_RESULTS_PER_QUERY
        page_token = None
        returned = 0
        pages = 0
        while returned < limit and pages < MAX_RESULTS_PER_QUERY // PAGE_SIZE:
            body = dict(base)
            if page_token:
                body["pageToken"] = page_token
            data = self._post(body, FIELD_MASKS[purpose])
            pages += 1
            for place in data.get("places") or []:
                if returned >= limit:
                    break
                returned += 1
                record = self._record(place, query)
                if capped and returned == limit:
                    record.warnings.append(
                        f"Google returns at most {MAX_RESULTS_PER_QUERY} results for one search; "
                        "split the area into smaller parts to find more.")
                yield record
            page_token = data.get("nextPageToken")
            if not page_token:
                return

    def _post(self, body: dict, field_mask: str = FIELD_MASK) -> dict:
        try:
            response = self.session.post(
                ENDPOINT,
                json=body,
                headers={"X-Goog-Api-Key": self.api_key, "X-Goog-FieldMask": field_mask},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ConnectorError(f"Places request failed: {type(exc).__name__}") from exc
        if response.status_code in (401, 403):
            raise ConnectorError("Places API rejected the key or project.", permanent=True, code="auth")
        if response.status_code == 429:
            raise ConnectorError("Places API rate limit reached.", code="rate_limited")
        if response.status_code >= 400:
            raise ConnectorError(f"Places API error {response.status_code}.",
                                 permanent=response.status_code < 500, code="http_error")
        return response.json()

    def _record(self, place: dict, query: DiscoveryQuery) -> SourceRecord:
        city = ""
        country = ""
        for component in place.get("addressComponents") or []:
            types = component.get("types") or []
            if "locality" in types or ("administrative_area_level_2" in types and not city):
                city = component.get("longText") or city
            if "country" in types:
                country = component.get("longText") or ""
        place_id = place.get("id")
        return SourceRecord(
            source_key=self.source_key,
            external_id=place_id,
            source_url=f"https://www.google.com/maps/place/?q=place_id:{place_id}" if place_id else None,
            fields={
                "business_name": (place.get("displayName") or {}).get("text"),
                "industry": (place.get("primaryTypeDisplayName") or {}).get("text") or query.keyword,
                "website": place.get("websiteUri"),
                "phone": place.get("internationalPhoneNumber") or place.get("nationalPhoneNumber"),
                "address": place.get("formattedAddress"),
                "city": city or query.location,
                "country": country,
                "rating": place.get("rating"),
                "review_count": place.get("userRatingCount"),
            },
            retrieved_at=datetime.now(timezone.utc).isoformat(),
        )
