"""Territory planning: splitting at the provider cap, bounds, cursor, market country."""

import unittest

from reckon_sales_agent.discovery.planner import (
    MAX_PER_QUERY,
    MAX_QUERIES,
    saturation_followups,
    spread_plan,
)
from reckon_sales_agent.discovery.targeting import (
    market_country_code,
    market_country_label,
    plan_with_cursor,
    search_terms,
)


class SplitAtTheCap(unittest.TestCase):
    def test_a_target_above_one_search_is_split_into_areas(self):
        plan, nxt = spread_plan(["pharmacy"], ["Dhaka"], 100, 60, 100)
        self.assertGreater(len(plan), 1)
        self.assertTrue(all(p.split_from == "Dhaka" for p in plan))
        self.assertTrue(all(p.location.endswith(", Dhaka") for p in plan))
        self.assertEqual(sum(p.max_results for p in plan), 100)
        self.assertEqual(nxt, len(plan))

    def test_a_target_within_the_cap_is_not_split(self):
        plan, _ = spread_plan(["pharmacy"], ["Dhaka"], 60, 60, 100)
        self.assertEqual({p.location for p in plan}, {"Dhaka"})
        self.assertEqual(plan[0].split_from, "")

    def test_enough_pairs_means_no_split(self):
        plan, _ = spread_plan(["a", "b"], ["Dhaka", "Chattogram"], 100, 60, 100)
        self.assertEqual({p.location for p in plan}, {"Dhaka", "Chattogram"})

    def test_bounds_hold(self):
        plan, _ = spread_plan(["a", "b", "c"], ["Bangladesh"], 5000, 60, 150)
        self.assertLessEqual(len(plan), MAX_QUERIES)
        self.assertLessEqual(sum(p.max_results for p in plan), 150)  # platform max_results_per_job
        self.assertTrue(all(p.max_results <= MAX_PER_QUERY for p in plan))
        plan, _ = spread_plan(["a"], ["Dhaka"], 1000, 7, 1000)
        self.assertTrue(all(p.max_results <= 7 for p in plan))
        self.assertEqual(spread_plan(["a"], ["Dhaka"], 0, 20, 100)[0], [])
        self.assertEqual(spread_plan([], ["Dhaka"], 50, 20, 100), ([], 0))

    def test_unknown_places_are_never_invented(self):
        plan, _ = spread_plan(["a"], ["Atlantis"], 100, 60, 100)
        self.assertEqual({p.location for p in plan}, {"Atlantis"})

    def test_cursor_walks_every_split_area_over_runs(self):
        seen, start = set(), 0
        first, _ = spread_plan(["pharmacy"], ["Dhaka"], 100, 60, 100)
        total = len({p.location for p in first})
        for _run in range(40):
            plan, start = spread_plan(["pharmacy"], ["Dhaka"], 100, 60, 100, start)
            seen |= {p.location for p in plan}
        self.assertGreaterEqual(len(seen), total)
        self.assertLess(start, 40)

    def test_no_locations_still_works(self):
        plan, _ = spread_plan(["pharmacy"], [], 100, 60, 100)
        self.assertEqual(plan[0].query_text, "pharmacy")


class Followups(unittest.TestCase):
    def test_a_capped_search_gets_smaller_area_searches(self):
        out = saturation_followups("pharmacy", "Dhaka", 60, limit=4)
        self.assertEqual([p.query_text for p in out][:2], ["pharmacy in Motijheel, Dhaka", "pharmacy in Mirpur, Dhaka"])
        self.assertEqual(len(out), 4)
        self.assertTrue(all(p.split_from == "Dhaka" and p.max_results <= MAX_PER_QUERY for p in out))

    def test_nothing_when_under_the_cap_or_not_splittable(self):
        self.assertEqual(saturation_followups("pharmacy", "Dhaka", 59), [])
        self.assertEqual(saturation_followups("pharmacy", "Mirpur, Dhaka", 60), [])
        self.assertEqual(saturation_followups("pharmacy", "Atlantis", 60), [])


class ProfilePlan(unittest.TestCase):
    PROFILE = {"keywords": "pharmacy", "locations": [{"city": "Dhaka", "country": "Bangladesh"}]}

    def test_profile_plan_splits_and_keeps_cursor(self):
        plan, nxt = plan_with_cursor(self.PROFILE, 100, 60, 100)
        self.assertGreater(len(plan), 1)
        plan2, _ = plan_with_cursor(self.PROFILE, 100, 60, 100, nxt)
        self.assertEqual(plan2[0].query_text, "pharmacy in Bashundhara, Dhaka")  # continues after the last area searched
        self.assertEqual(nxt, len(plan))

    def test_bangla_area_in_a_profile(self):
        profile = {"keywords": "ফার্মেসি", "locations": [{"city": "ঢাকা", "area": "মিরপুর"}]}
        plan, _ = plan_with_cursor(profile, 20, 20, 100)
        self.assertEqual(plan[0].query_text, "ফার্মেসি in মিরপুর, ঢাকা")

    def test_categories_add_english_and_bangla_terms(self):
        terms = search_terms({"keywords": "pharmacy", "categories": ["pharmacy", "hospital_clinic"]})
        self.assertEqual(terms[0], "pharmacy")
        self.assertIn("ফার্মেসি", terms)
        self.assertIn("clinic", terms)
        self.assertEqual(search_terms({"categories": "grocery"})[0], "supershop")
        self.assertEqual(search_terms({"keywords": "x"}), ["x"])

    def test_a_business_type_of_several_words_is_not_mixed_with_industries(self):
        profile = {"industries": "Textile\nGarments", "b2b_segments": "hospitals and clinics\ndistributors"}
        self.assertEqual(search_terms(profile),
                         ["hospitals and clinics", "Textile distributors", "Garments distributors"])


class MarketCountry(unittest.TestCase):
    def test_from_stated_country(self):
        self.assertEqual(market_country_code({"locations": [{"city": "Dubai", "country": "United Arab Emirates"}]}), "AE")
        self.assertEqual(market_country_code({"locations": [{"city": "X", "country": "ভারত"}]}), "IN")
        self.assertEqual(market_country_code({"locations": [{"country": "Bangladesh"}, {"country": ""}]}), "BD")

    def test_from_places_when_no_country_is_stated(self):
        self.assertEqual(market_country_code({"locations": [{"city": "Dhaka", "area": "Mirpur"}]}), "BD")
        self.assertEqual(market_country_code({"locations": [{"city": "Kuala Lumpur"}]}), "MY")

    def test_defaults_and_unknowns(self):
        self.assertEqual(market_country_code(None), "BD")
        self.assertEqual(market_country_code({}), "BD")
        self.assertEqual(market_country_code({"locations": [{"city": "Somewhere"}]}), "BD")
        self.assertEqual(market_country_code({"locations": [{"city": "X", "country": "Narnia"}]}), "")
        self.assertEqual(market_country_code({"locations": [{"country": "India"}, {"country": "Nepal"}]}), "")
        self.assertEqual(market_country_label({"locations": [{"country": "India"}]}), "India")
        self.assertEqual(market_country_label({"locations": [{"country": "Narnia"}]}), "Bangladesh")


if __name__ == "__main__":
    unittest.main()
