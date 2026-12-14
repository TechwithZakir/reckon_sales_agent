"""Places lookup by reference (pure, fake HTTP session) and the reference parser."""
import unittest
from types import SimpleNamespace

import requests

from reckon_sales_agent.connectors.base import ConnectorError
from reckon_sales_agent.connectors.places_lookup import (
    DETAILS_FIELD_MASK,
    SEARCH_FIELD_MASK,
    parse_maps_reference,
    place_details,
    search_reference,
)

KEY = "AIzaSECRETKEY123"
PLACE = {"id": "ChIJabcdefgh1", "displayName": {"text": "Acme Pharma"}, "formattedAddress": "Gulshan, Dhaka",
         "location": {"latitude": 23.79, "longitude": 90.41}, "primaryTypeDisplayName": {"text": "Pharmacy"},
         "googleMapsUri": "https://maps.google.com/?cid=1"}


class Session:
    def __init__(self, status=200, payload=None, exc=None):
        self.status, self.payload, self.exc, self.calls = status, payload if payload is not None else {}, exc, []

    def _go(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if self.exc:
            raise self.exc
        return SimpleNamespace(status_code=self.status, json=lambda: self.payload)

    def post(self, url, **kw):
        return self._go("post", url, **kw)

    def get(self, url, **kw):
        return self._go("get", url, **kw)


class SearchTests(unittest.TestCase):
    def test_body_mask_and_candidates(self):
        s = Session(payload={"places": [PLACE] * 5})
        hooks = []
        out = search_reference(KEY, "Acme Pharma", 23.79, 90.41, "bd", s, on_usage=hooks.append)
        method, url, kw = s.calls[0]
        self.assertEqual(url, "https://places.googleapis.com/v1/places:searchText")
        self.assertEqual(kw["json"]["maxResultCount"], 3)
        self.assertEqual(kw["json"]["regionCode"], "BD")
        circle = kw["json"]["locationBias"]["circle"]
        self.assertEqual(circle["center"], {"latitude": 23.79, "longitude": 90.41})
        self.assertEqual(kw["headers"]["X-Goog-FieldMask"], SEARCH_FIELD_MASK)
        self.assertEqual(kw["timeout"], 10)
        self.assertEqual(len(out), 3)
        self.assertEqual((out[0].place_id, out[0].name, out[0].category), ("ChIJabcdefgh1", "Acme Pharma", "Pharmacy"))
        self.assertEqual(out[0].lat, 23.79)
        self.assertEqual(hooks, [{"operation": "text_search", "tier": "pro", "ok": True, "results": 3, "status": 200}])

    def test_search_mask_is_pro_tier_only(self):
        for banned in ("websiteUri", "PhoneNumber", "rating", "userRatingCount"):
            self.assertNotIn(banned, SEARCH_FIELD_MASK)
        for wanted in ("places.id", "places.displayName", "places.formattedAddress", "places.location",
                       "places.primaryTypeDisplayName", "places.googleMapsUri"):
            self.assertIn(wanted, SEARCH_FIELD_MASK.split(","))

    def test_retention_stamp_is_30_days(self):
        out = search_reference(KEY, "x", None, None, None, Session(payload={"places": [PLACE]}))
        from datetime import datetime
        delta = datetime.fromisoformat(out[0].retain_until) - datetime.fromisoformat(out[0].retrieved_at)
        self.assertEqual(delta.days, 30)

    def test_no_coordinates_means_no_bias(self):
        s = Session(payload={})
        self.assertEqual(search_reference(KEY, "Acme", None, None, "", s), [])
        self.assertNotIn("locationBias", s.calls[0][2]["json"])
        self.assertNotIn("regionCode", s.calls[0][2]["json"])

    def test_bad_input_never_calls_out(self):
        s = Session()
        for args in ((KEY, "", 1, 1, "BD"), (KEY, "a", 91, 1, "BD"), (KEY, "a", "x", 1, "BD"), ("", "a", 1, 1, "BD")):
            with self.assertRaises(ConnectorError):
                search_reference(*args, s)
        self.assertEqual(s.calls, [])

    def test_error_mapping(self):
        cases = {401: ("auth", True), 403: ("auth", True), 429: ("rate_limited", False),
                 500: ("upstream_unavailable", False), 503: ("upstream_unavailable", False),
                 400: ("bad_request", True)}
        for status, (code, permanent) in cases.items():
            hooks = []
            with self.assertRaises(ConnectorError) as ctx:
                search_reference(KEY, "a", 1, 1, "BD", Session(status=status), on_usage=hooks.append)
            self.assertEqual((ctx.exception.code, ctx.exception.permanent), (code, permanent), status)
            self.assertFalse(hooks[0]["ok"])

    def test_timeout_and_network_errors_hide_the_key(self):
        with self.assertRaises(ConnectorError) as ctx:
            search_reference(KEY, "a", 1, 1, "BD", Session(exc=requests.Timeout(f"boom {KEY}")))
        self.assertEqual(ctx.exception.code, "timeout")
        with self.assertRaises(ConnectorError) as ctx:
            search_reference(KEY, "a", 1, 1, "BD", Session(exc=requests.ConnectionError(f"url?key={KEY}")))
        self.assertEqual(ctx.exception.code, "network")
        self.assertNotIn(KEY, str(ctx.exception))

    def test_broken_usage_hook_does_not_break_the_lookup(self):
        def bad(_):
            raise RuntimeError("counter down")
        self.assertEqual(len(search_reference(KEY, "a", 1, 1, "BD", Session(payload={"places": [PLACE]}), on_usage=bad)), 1)

    def test_garbage_answer(self):
        with self.assertRaises(ConnectorError) as ctx:
            search_reference(KEY, "a", 1, 1, "BD", Session(payload=["x"]))
        self.assertEqual(ctx.exception.code, "bad_response")


class DetailsTests(unittest.TestCase):
    def test_details_fields_and_url(self):
        s = Session(payload={"id": "ChIJabcdefgh1", "websiteUri": "https://acme.com.bd", "nationalPhoneNumber": "01711",
                             "internationalPhoneNumber": "+880 1711", "rating": 4.5, "userRatingCount": 12})
        hooks = []
        d = place_details(KEY, "ChIJabcdefgh1", s, on_usage=hooks.append)
        method, url, kw = s.calls[0]
        self.assertEqual((method, url), ("get", "https://places.googleapis.com/v1/places/ChIJabcdefgh1"))
        self.assertEqual(kw["headers"]["X-Goog-FieldMask"], DETAILS_FIELD_MASK)
        self.assertEqual((d.website, d.international_phone, d.rating, d.review_count),
                         ("https://acme.com.bd", "+880 1711", 4.5, 12))
        self.assertEqual(hooks[0]["tier"], "enterprise")

    def test_place_id_cannot_inject_a_path(self):
        s = Session()
        for bad in ("../../x", "abc/def12345", "a b", "", None, "short"):
            with self.assertRaises(ConnectorError):
                place_details(KEY, bad, s)
        self.assertEqual(s.calls, [])

    def test_not_found_and_server_errors(self):
        with self.assertRaises(ConnectorError) as ctx:
            place_details(KEY, "ChIJabcdefgh1", Session(status=404))
        self.assertEqual(ctx.exception.code, "not_found")
        with self.assertRaises(ConnectorError) as ctx:
            place_details(KEY, "ChIJabcdefgh1", Session(status=502))
        self.assertFalse(ctx.exception.permanent)


class ReferenceParserTests(unittest.TestCase):
    def test_place_url_and_title(self):
        ref = parse_maps_reference(
            "https://www.google.com.bd/maps/place/Acme+Pharma/@23.7925,90.4078,17z/data=!3m1!4b1",
            "Acme Pharma - Google Maps")
        self.assertEqual((ref.name, ref.lat, ref.lng, ref.region), ("Acme Pharma", 23.7925, 90.4078, "BD"))

    def test_name_from_slug_when_no_title(self):
        ref = parse_maps_reference("https://www.google.co.uk/maps/place/Caf%C3%A9+Nero/@51.5,-0.12,15z", "")
        self.assertEqual((ref.name, ref.lat, ref.lng, ref.region), ("Café Nero", 51.5, -0.12, "GB"))

    def test_plain_google_com_has_no_region_unless_gl(self):
        self.assertIsNone(parse_maps_reference("https://www.google.com/maps/place/A/@1.5,2.5,3z", "").region)
        self.assertEqual(parse_maps_reference("https://www.google.com/maps/place/A/@1.5,2.5,3z?gl=de", "").region, "DE")

    def test_data_segment_fallback(self):
        ref = parse_maps_reference("https://www.google.com/maps/place/A/data=!3m1!4b1!8m2!3d23.5!4d90.25", "")
        self.assertEqual((ref.lat, ref.lng), (23.5, 90.25))

    def test_foreign_host_gives_title_only(self):
        ref = parse_maps_reference("https://evil.example/maps/place/X/@1.5,2.5,3z", "Real Shop - Google Maps")
        self.assertEqual((ref.name, ref.lat, ref.lng, ref.region), ("Real Shop", None, None, None))
        self.assertIsNone(parse_maps_reference("https://notgoogle.com/maps/@1.5,2.5,3z", "").lat)

    def test_garbage_and_out_of_range(self):
        for url in ("", "not a url", "http://[bad", None):
            self.assertEqual(parse_maps_reference(url, None), parse_maps_reference("", ""))
        self.assertIsNone(parse_maps_reference("https://www.google.com/maps/@99.5,2.5,3z", "").lat)

    def test_never_fetches(self):
        import reckon_sales_agent.connectors.places_lookup as mod
        calls = []
        orig = mod.requests.Session
        mod.requests.Session = lambda *a, **k: calls.append(1)
        try:
            parse_maps_reference("https://www.google.com/maps/place/A/@1,2,3z", "A - Google Maps")
        finally:
            mod.requests.Session = orig
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
