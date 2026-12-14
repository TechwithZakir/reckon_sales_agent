"""Hardened Google Places discovery connector: field masks, bounds, region, 60-result cap, cost estimate."""
import unittest
from types import SimpleNamespace

from reckon_sales_agent.connectors.base import DiscoveryQuery
from reckon_sales_agent.connectors.google_places import (
    FIELD_MASKS,
    PRICING_DATE,
    GooglePlacesConnector,
    estimate_cost,
    field_tier,
)


class Session:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def post(self, url, json, headers, timeout):
        self.calls.append((json, headers))
        return SimpleNamespace(status_code=200, json=lambda: self.pages[len(self.calls) - 1])


def page(start, n, token=None):
    out = {"places": [{"id": f"p{i}", "displayName": {"text": f"B{i}"}} for i in range(start, start + n)]}
    if token:
        out["nextPageToken"] = token
    return out


def connector(session):
    return GooglePlacesConnector("k", enabled=True, terms_reviewed=True, session=session)


class DiscoveryTests(unittest.TestCase):
    def test_default_region_bd_and_page_size_20(self):
        s = Session([page(0, 2)])
        list(connector(s).discover(DiscoveryQuery("a", "b", "a in b", 5)))
        self.assertEqual((s.calls[0][0]["regionCode"], s.calls[0][0]["pageSize"]), ("BD", 20))

    def test_region_from_campaign(self):
        s = Session([page(0, 1)])
        list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5, {"region_code": "ke"})))
        self.assertEqual(s.calls[0][0]["regionCode"], "KE")
        s = Session([page(0, 1)])
        list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5, {"region_code": "nonsense"})))
        self.assertEqual(s.calls[0][0]["regionCode"], "BD")

    def test_purpose_chooses_mask(self):
        for purpose, tier in (("ids", "ids"), ("discovery", "pro"), ("full", "enterprise")):
            s = Session([page(0, 1)])
            list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5, {"purpose": purpose})))
            self.assertEqual(s.calls[0][1]["X-Goog-FieldMask"], FIELD_MASKS[purpose])
            self.assertEqual(field_tier(purpose), tier)
        self.assertNotIn("websiteUri", FIELD_MASKS["discovery"])
        s = Session([page(0, 1)])
        list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5)))
        self.assertEqual(s.calls[0][1]["X-Goog-FieldMask"], FIELD_MASKS["full"])  # default unchanged

    def test_bounding_box_restricts_or_biases(self):
        box = {"south": 23.7, "west": 90.3, "north": 23.8, "east": 90.4}
        s = Session([page(0, 1)])
        list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5, {"bounds": box})))
        rect = s.calls[0][0]["locationRestriction"]["rectangle"]
        self.assertEqual(rect["low"], {"latitude": 23.7, "longitude": 90.3})
        self.assertEqual(rect["high"], {"latitude": 23.8, "longitude": 90.4})
        s = Session([page(0, 1)])
        low_high = {"low": {"lat": 1, "lng": 2}, "high": {"lat": 3, "lng": 4}}
        list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5, {"bounds": low_high, "bounds_mode": "bias"})))
        self.assertIn("locationBias", s.calls[0][0])
        self.assertNotIn("locationRestriction", s.calls[0][0])

    def test_unusable_bounds_are_ignored(self):
        for bad in ({"south": 50, "west": 1, "north": 40, "east": 2}, {"south": "x"}, {}):
            s = Session([page(0, 1)])
            list(connector(s).discover(DiscoveryQuery("a", "b", "q", 5, {"bounds": bad})))
            self.assertNotIn("locationRestriction", s.calls[0][0])

    def test_sixty_result_cap_is_explicit(self):
        s = Session([page(0, 20, "t1"), page(20, 20, "t2"), page(40, 20, "t3"), page(60, 20)])
        records = list(connector(s).discover(DiscoveryQuery("a", "b", "q", 200)))
        self.assertEqual(len(records), 60)
        self.assertEqual(len(s.calls), 3)
        self.assertTrue(records[-1].warnings)
        self.assertFalse(records[0].warnings)
        self.assertEqual(s.calls[2][0]["pageToken"], "t2")

    def test_no_warning_when_under_the_cap(self):
        s = Session([page(0, 20, "t1"), page(20, 10)])
        records = list(connector(s).discover(DiscoveryQuery("a", "b", "q", 30)))
        self.assertEqual(len(records), 30)
        self.assertFalse(any(r.warnings for r in records))


class CostTests(unittest.TestCase):
    def test_pricing_date_constant(self):
        self.assertEqual(PRICING_DATE, "2026-12-14")

    def test_calls_per_query(self):
        q = lambda n: DiscoveryQuery("a", "b", "q", n)  # noqa: E731
        self.assertEqual(estimate_cost([q(20)], "discovery").calls, 1)
        self.assertEqual(estimate_cost([q(21)], "discovery").calls, 2)
        self.assertEqual(estimate_cost([q(500)], "discovery").calls, 3)  # capped at 60 results
        self.assertEqual(estimate_cost([q(20), q(60), 5], "discovery").calls, 5)

    def test_free_allowance_then_list_price(self):
        within = estimate_cost([60] * 100, "discovery")  # 300 calls
        self.assertEqual((within.calls, within.billable_calls, within.usd), (300, 0, 0.0))
        over = estimate_cost([60] * 2000, "discovery")  # 6000 calls, 5000 free
        self.assertEqual((over.billable_calls, over.usd), (1000, 32.0))
        ent = estimate_cost([60] * 500, "full")  # 1500 calls, 1000 free
        self.assertEqual((ent.tier, ent.billable_calls, ent.usd), ("enterprise", 500, 17.5))

    def test_used_this_month_eats_the_allowance(self):
        e = estimate_cost([60] * 10, "full", used_this_month=1000)
        self.assertEqual((e.calls, e.billable_calls, e.usd), (30, 30, 1.05))

    def test_ids_only_is_free_and_mask_list_is_accepted(self):
        self.assertEqual(estimate_cost([60] * 5000, "ids").usd, 0.0)
        self.assertEqual(field_tier(["places.id", "places.displayName"]), "pro")
        self.assertEqual(field_tier(["places.id", "places.websiteUri"]), "enterprise")
        self.assertEqual(field_tier(["id"]), "ids")


if __name__ == "__main__":
    unittest.main()
