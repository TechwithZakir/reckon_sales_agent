"""Places API (New) lookup by reference: the server half of the "Save to Reckon" extension (pure, no Frappe).

The extension sends only what the user is looking at (page address and title). ``parse_maps_reference`` reads those two
strings (it never fetches the page) and ``search_reference`` asks the official Places API (New) for up to three
candidates with the Company's own key. After the user picks one, ``place_details`` fetches the Enterprise fields.

Cost control: the search field mask holds only IDs and Pro fields (no website, no phone), so it bills at the Pro tier;
the Enterprise call happens once, after the user's choice.

Storage follows ``connectors/google_places.py``: ``place_id`` may be kept indefinitely, every other Places field only
for ``RETENTION_DAYS`` and never copied to the CRM until our own website research re-establishes it (``FIELD_POLICY``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, unquote_plus, urlsplit

import requests

from reckon_sales_agent.connectors.base import ConnectorError

SEARCH_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
DETAILS_ENDPOINT = "https://places.googleapis.com/v1/places/"
MAX_CANDIDATES = 3
BIAS_RADIUS_M = 500.0
TIMEOUT = 10

# IDs and Pro fields only: the cheap tier. No websiteUri, no phone numbers.
SEARCH_FIELD_MASK = ",".join(f"places.{f}" for f in (
    "id", "displayName", "formattedAddress", "location", "primaryTypeDisplayName", "googleMapsUri"))
# Enterprise fields, fetched only after the user picked a candidate.
DETAILS_FIELD_MASK = "id,websiteUri,nationalPhoneNumber,internationalPhoneNumber,rating,userRatingCount"

RETENTION_DAYS = 30
ATTRIBUTION = "Google Maps"
FIELD_POLICY = {"persist": True, "retention_days": RETENTION_DAYS, "crm_sync": False, "attribution": ATTRIBUTION}

_PLACE_ID = re.compile(r"^[A-Za-z0-9_-]{8,300}$")
_REGION = re.compile(r"^[A-Za-z]{2}$")

UsageHook = Callable[[dict], None]


@dataclass(frozen=True)
class PlaceCandidate:
    place_id: str
    name: str
    address: str
    lat: float | None
    lng: float | None
    category: str
    maps_uri: str
    retrieved_at: str
    retain_until: str  # every field except place_id must be deleted after this moment


@dataclass(frozen=True)
class PlaceDetails:
    place_id: str
    website: str | None
    national_phone: str | None
    international_phone: str | None
    rating: float | None
    review_count: int | None
    retrieved_at: str
    retain_until: str


@dataclass(frozen=True)
class MapsReference:
    name: str | None
    lat: float | None
    lng: float | None
    region: str | None  # two-letter region hint from the domain, or None


# ---------------------------------------------------------------- reference parsing (strings only, never fetches)

_AT = re.compile(r"@(-?\d{1,3}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)")
_DATA = re.compile(r"!3d(-?\d{1,3}(?:\.\d+)?)!4d(-?\d{1,3}(?:\.\d+)?)")
_CCTLD_FIX = {"uk": "GB"}


def _valid_coords(lat: float, lng: float) -> bool:
    return -90 <= lat <= 90 and -180 <= lng <= 180


def _region_from_host(host: str) -> str | None:
    labels = host.lower().split(".")
    if "google" not in labels:
        return None
    tail = labels[labels.index("google") + 1:]
    if not tail:
        return None
    code = tail[-1]
    if len(tail) == 1 and code == "com":
        return None
    if len(code) == 2 and code.isalpha():
        return _CCTLD_FIX.get(code, code.upper())
    return None


def parse_maps_reference(page_url: str, page_title: str = "") -> MapsReference:
    """Name, coordinates and region hint from a Google Maps page address and title. Reads strings only."""
    url = (page_url or "").strip()[:2000]
    title = (page_title or "").strip()[:300]
    try:
        parts = urlsplit(url)
    except ValueError:
        parts = urlsplit("")
    host = (parts.hostname or "").lower()
    is_google = bool(host) and "google" in host.split(".")
    name = None
    if title:
        cleaned = re.sub(r"\s+[-–—]\s+Google\s+Maps\s*$", "", title, flags=re.I).strip()
        if cleaned and cleaned.lower() != "google maps":
            name = cleaned
    lat = lng = None
    region = None
    if is_google:
        match = _AT.search(parts.path) or _DATA.search(url)
        if match:
            a, b = float(match.group(1)), float(match.group(2))
            if _valid_coords(a, b):
                lat, lng = a, b
        segments = [s for s in parts.path.split("/") if s]
        if name is None and "place" in segments:
            index = segments.index("place") + 1
            if index < len(segments) and not segments[index].startswith("@"):
                slug = unquote_plus(segments[index]).strip()
                if slug:
                    name = slug
        region = _region_from_host(host)
        if region is None:
            gl = (parse_qs(parts.query).get("gl") or [""])[0]
            region = gl.upper() if _REGION.match(gl) else None
    return MapsReference(name=name[:200] if name else None, lat=lat, lng=lng, region=region)


# ---------------------------------------------------------------- API calls

def _redact(text: str, api_key: str) -> str:
    if api_key:
        text = text.replace(api_key, "[redacted]")
    return re.sub(r"(?i)(key=)[^&\s]+", r"\1[redacted]", text)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamps() -> tuple[str, str]:
    now = _now()
    return now.isoformat(), (now + timedelta(days=RETENTION_DAYS)).isoformat()


def _count(on_usage: UsageHook | None, operation: str, tier: str, ok: bool, results: int = 0, status: int | None = None):
    if on_usage:
        try:
            on_usage({"operation": operation, "tier": tier, "ok": ok, "results": results, "status": status})
        except Exception:  # noqa: BLE001 - a counting problem must never break the lookup
            pass


def _check_key(api_key) -> str:
    if not api_key or not isinstance(api_key, str):
        raise ConnectorError("No Google Places API key is configured.", permanent=True, code="no_key")
    return api_key


def _raise_for_status(response, api_key: str) -> None:
    status = response.status_code
    if status < 400:
        return
    if status in (401, 403):
        raise ConnectorError("Places API rejected the key or project.", permanent=True, code="auth")
    if status == 404:
        raise ConnectorError("Place not found.", permanent=True, code="not_found")
    if status == 429:
        raise ConnectorError("Places API rate limit reached.", code="rate_limited")
    if status >= 500:
        raise ConnectorError(f"Places API unavailable ({status}).", code="upstream_unavailable")
    raise ConnectorError(f"Places API refused the request ({status}).", permanent=True, code="bad_request")


def _request(session, method: str, url: str, api_key: str, mask: str, body: dict | None):
    headers = {"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": mask}
    try:
        if method == "post":
            return session.post(url, json=body, headers=headers, timeout=TIMEOUT)
        return session.get(url, headers=headers, timeout=TIMEOUT)
    except requests.Timeout as exc:
        raise ConnectorError("Places request timed out.", code="timeout") from exc
    except requests.RequestException as exc:
        raise ConnectorError(_redact(f"Places request failed: {type(exc).__name__}", api_key), code="network") from exc


def _json(response, api_key: str) -> dict:
    try:
        data = response.json()
    except ValueError as exc:
        raise ConnectorError("Places API returned an unreadable answer.", code="bad_response") from exc
    if not isinstance(data, dict):
        raise ConnectorError("Places API returned an unreadable answer.", code="bad_response")
    return data


def search_reference(api_key, name, lat, lng, region, session=None, on_usage: UsageHook | None = None
                     ) -> list[PlaceCandidate]:
    """Text Search with a small bias circle around lat/lng; at most three candidates, Pro-tier fields only."""
    key = _check_key(api_key)
    text = (name or "").strip()[:200]
    if not text:
        raise ConnectorError("A business name is needed to look it up.", permanent=True, code="bad_request")
    body: dict = {"textQuery": text, "maxResultCount": MAX_CANDIDATES}
    if lat is not None and lng is not None:
        try:
            la, ln = float(lat), float(lng)
        except (TypeError, ValueError):
            raise ConnectorError("Coordinates are not numbers.", permanent=True, code="bad_request") from None
        if not _valid_coords(la, ln):
            raise ConnectorError("Coordinates are out of range.", permanent=True, code="bad_request")
        body["locationBias"] = {"circle": {"center": {"latitude": la, "longitude": ln}, "radius": BIAS_RADIUS_M}}
    if region and _REGION.match(str(region)):
        body["regionCode"] = str(region).upper()
    session = session or requests.Session()
    try:
        response = _request(session, "post", SEARCH_ENDPOINT, key, SEARCH_FIELD_MASK, body)
        _raise_for_status(response, key)
        data = _json(response, key)
    except ConnectorError:
        _count(on_usage, "text_search", "pro", False)
        raise
    places = [p for p in (data.get("places") or []) if isinstance(p, dict) and p.get("id")][:MAX_CANDIDATES]
    _count(on_usage, "text_search", "pro", True, len(places), response.status_code)
    retrieved, until = _stamps()
    out = []
    for place in places:
        location = place.get("location") or {}
        out.append(PlaceCandidate(
            place_id=str(place["id"]),
            name=(place.get("displayName") or {}).get("text") or "",
            address=place.get("formattedAddress") or "",
            lat=location.get("latitude"),
            lng=location.get("longitude"),
            category=(place.get("primaryTypeDisplayName") or {}).get("text") or "",
            maps_uri=place.get("googleMapsUri") or "",
            retrieved_at=retrieved,
            retain_until=until,
        ))
    return out


def place_details(api_key, place_id, session=None, on_usage: UsageHook | None = None) -> PlaceDetails:
    """Enterprise fields for one place the user picked."""
    key = _check_key(api_key)
    pid = str(place_id or "").strip()
    if not _PLACE_ID.match(pid):
        raise ConnectorError("That place ID is not valid.", permanent=True, code="bad_request")
    session = session or requests.Session()
    try:
        response = _request(session, "get", DETAILS_ENDPOINT + pid, key, DETAILS_FIELD_MASK, None)
        _raise_for_status(response, key)
        data = _json(response, key)
    except ConnectorError:
        _count(on_usage, "place_details", "enterprise", False)
        raise
    _count(on_usage, "place_details", "enterprise", True, 1, response.status_code)
    retrieved, until = _stamps()
    count = data.get("userRatingCount")
    return PlaceDetails(
        place_id=data.get("id") or pid,
        website=data.get("websiteUri"),
        national_phone=data.get("nationalPhoneNumber"),
        international_phone=data.get("internationalPhoneNumber"),
        rating=data.get("rating"),
        review_count=int(count) if isinstance(count, (int, float)) else None,
        retrieved_at=retrieved,
        retain_until=until,
    )
