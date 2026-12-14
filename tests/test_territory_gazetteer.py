"""Gazetteer, categories, sub-area splitting and market country (pure: no Frappe)."""

import unittest

from reckon_sales_agent.discovery import gazetteer as g
from reckon_sales_agent.discovery.data.bangladesh import AREAS, DIVISIONS


class GazetteerData(unittest.TestCase):
    def test_bangladesh_has_8_divisions_and_64_districts_with_bangla_names(self):
        districts = [d for _n, _b, ds in DIVISIONS for d in ds]
        self.assertEqual(len(DIVISIONS), 8)
        self.assertEqual(len(districts), 64)
        self.assertEqual(len({n for n, _ in districts}), 64)
        for name, bn in districts:
            self.assertTrue(bn, name)
        self.assertTrue(set(AREAS) <= {n for n, _ in districts})

    def test_every_country_has_unique_code_and_bangla_name(self):
        presets = g.country_presets()
        self.assertEqual(len({c["code"] for c in presets}), len(presets))
        self.assertTrue(all(c["bn"] for c in presets))
        self.assertTrue(all(c["cities"] for c in presets if c["code"] != "BD"))


class Resolve(unittest.TestCase):
    def test_resolves_english_and_bangla_labels(self):
        self.assertEqual(g.resolve_place("Mirpur, Dhaka").kind, "area")
        self.assertEqual(g.resolve_place("  mirpur ,  DHAKA ").name, "Mirpur")
        self.assertEqual(g.resolve_place("মিরপুর, ঢাকা").label, "Mirpur, Dhaka")
        self.assertEqual(g.resolve_place("ঢাকা").kind, "district")
        self.assertEqual(g.resolve_place("Dhaka").kind, "district")  # the city, not the division
        self.assertEqual(g.resolve_place("Dhaka Division").kind, "division")
        self.assertEqual(g.resolve_place("ঢাকা বিভাগ").kind, "division")
        self.assertEqual(g.resolve_place("Mirpur, Dhaka, Bangladesh").label, "Mirpur, Dhaka")
        self.assertEqual(g.resolve_place("Bangladesh").kind, "country")
        self.assertEqual(g.resolve_place("Dubai").country, "AE")

    def test_unknown_or_empty_is_none(self):
        for label in (None, "", "Atlantis", "Mirpur"):  # a bare area name is ambiguous across the world
            self.assertIsNone(g.resolve_place(label), label)

    def test_same_area_name_in_two_cities_stays_separate(self):
        self.assertEqual(g.resolve_place("Uposhohor, Sylhet").parent, "bd:district:sylhet")
        self.assertEqual(g.resolve_place("Uposhohor, Rajshahi").parent, "bd:district:rajshahi")


class Expand(unittest.TestCase):
    def test_district_splits_into_areas_busiest_first(self):
        out = g.expand_places(["Dhaka"], 5)
        self.assertEqual(out[0], "Motijheel, Dhaka")
        self.assertGreaterEqual(len(out), 5)

    def test_division_splits_into_districts_then_only_as_far_as_needed(self):
        districts = g.expand_places(["Sylhet Division"], 3)
        self.assertEqual(districts, ["Sylhet", "Moulvibazar", "Habiganj", "Sunamganj"])
        deeper = g.expand_places(["Sylhet Division"], 6)
        self.assertIn("Zindabazar, Sylhet", deeper)  # the broadest splittable place is split next

    def test_country_splits_into_cities_and_bangladesh_into_divisions(self):
        self.assertIn("Dubai", g.expand_places(["United Arab Emirates"], 2))
        self.assertEqual(g.expand_places(["Bangladesh"], 2)[0], "Dhaka Division")

    def test_unsplittable_places_stay_and_the_size_is_bounded(self):
        self.assertEqual(g.expand_places(["Mirpur, Dhaka", "Nowhere"], 10), ["Mirpur, Dhaka", "Nowhere"])
        self.assertLessEqual(len(g.expand_places(["Bangladesh"], 500)), g.MAX_PLACES)
        self.assertEqual(g.expand_places([], 5), [])

    def test_no_duplicates_when_a_part_is_already_listed(self):
        out = g.expand_places(["Dhaka", "Mirpur, Dhaka"], 6)
        self.assertEqual(len([x for x in out if x == "Mirpur, Dhaka"]), 1)

    def test_origin_is_kept(self):
        pairs = dict(g.expand_with_origin(["Dhaka", "Khulna"], 3))
        self.assertEqual(pairs["Mirpur, Dhaka"], "Dhaka")

    def test_sub_areas_for_followups(self):
        self.assertEqual(len(g.sub_areas("Dhaka", 5)), 5)
        self.assertEqual(g.sub_areas("Mirpur, Dhaka"), [])
        self.assertEqual(g.sub_areas("Atlantis"), [])


class Countries(unittest.TestCase):
    def test_country_codes_from_names_in_either_language(self):
        for name, code in (("Bangladesh", "BD"), ("বাংলাদেশ", "BD"), (" india ", "IN"), ("UAE", "AE"),
                           ("UK", "GB"), ("ভারত", "IN"), ("us", "US")):
            self.assertEqual(g.country_code(name), code, name)
        self.assertEqual(g.country_code("Narnia"), "")
        self.assertEqual(g.country_name("my"), "Malaysia")


class Categories(unittest.TestCase):
    def test_every_category_has_both_languages_and_place_types(self):
        cats = g.categories()
        self.assertGreaterEqual(len(cats), 20)
        self.assertEqual(len({c.id for c in cats}), len(cats))
        for c in cats:
            self.assertTrue(c.keywords and c.keywords_bn and c.place_types and c.label_bn, c.id)

    def test_terms_are_english_first_then_bangla_and_deduplicated(self):
        terms = g.category_terms(["pharmacy", "pharmacy", "nonsense"])
        self.assertEqual(terms[:3], ["pharmacy", "medicine shop", "drug store"])
        self.assertIn("ফার্মেসি", terms)
        self.assertEqual(len(terms), len(set(terms)))

    def test_find_category_by_keyword_label_or_bangla(self):
        self.assertEqual(g.find_category("Medicine Shop").id, "pharmacy")
        self.assertEqual(g.find_category("ফার্মেসি").id, "pharmacy")
        self.assertEqual(g.find_category("grocery").id if g.find_category("grocery") else "", "grocery")
        self.assertIsNone(g.find_category("quantum widgets"))

    def test_place_types(self):
        self.assertEqual(g.place_types_for(["pharmacy", "hospital_clinic"])[:2], ["pharmacy", "drugstore"])
        self.assertEqual(g.place_types_for(["x"]), [])

    def test_catalog_is_plain_data(self):
        row = g.category_catalog()[0]
        self.assertEqual(set(row), {"id", "label", "label_bn", "keywords", "keywords_bn", "place_types"})
        tree = g.bangladesh_tree()
        self.assertEqual(tree[0]["districts"][0]["areas"][0]["label"], "Motijheel, Dhaka")


if __name__ == "__main__":
    unittest.main()
