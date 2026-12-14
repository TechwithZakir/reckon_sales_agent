"""The one place the capture feature talks to the Places connector (LC2's ``connectors/places_lookup.py``).

Provider SDK/HTTP stays inside the connector. This adapter picks the Company's own key, translates connector errors into the
API's plain refusals and turns the typed results into plain dicts. Tests patch ``connector()``.
"""

from __future__ import annotations

from reckon_sales_agent.connectors.base import ConnectorError

from .errors import CaptureError


def connector():
    from reckon_sales_agent.connectors import places_lookup

    return places_lookup


def _refuse(exc: ConnectorError) -> CaptureError:
    code = getattr(exc, "code", "") or ""
    if code == "no_key":
        return CaptureError(409, "no_places_key", "Add your own Google Places key in your Sales Agent settings first.")
    if code == "auth":
        return CaptureError(409, "no_places_key", "Google did not accept your Places key. Check it in your Sales Agent settings.")
    return CaptureError(502, "places_unavailable", "Google Places could not be reached just now. You can still save by typing it in.")


def search(api_key: str, name: str, lat, lng, region, session=None) -> list[dict]:
    try:
        found = connector().search_reference(api_key, name, lat, lng, region, session=session)
    except ConnectorError as exc:
        raise _refuse(exc) from None
    return [{"place_id": c.place_id, "name": c.name, "address": c.address, "category": c.category, "lat": c.lat, "lng": c.lng}
            for c in found]


def details(api_key: str, place_id: str, session=None):
    """The connector's ``PlaceDetails`` or None when the lookup failed (the capture still goes ahead without it)."""
    try:
        return connector().place_details(api_key, place_id, session=session)
    except ConnectorError:
        return None


def parse_reference(page_url: str, page_title: str):
    return connector().parse_maps_reference(page_url, page_title)


FIELD_POLICY = {"persist": True, "retention_days": 30, "crm_sync": False, "attribution": "Google Maps"}


def field_policy() -> dict:
    return getattr(connector(), "FIELD_POLICY", FIELD_POLICY)
