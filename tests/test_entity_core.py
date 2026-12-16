"""Entity resolution v2: names (Bangla and English), addresses, blocking, scoring, merge planning. No Frappe."""
import unittest

from reckon_sales_agent.discovery import entity as E


class NameTests(unittest.TestCase):
    def test_bangla_and_english_spellings_match(self):
        self.assertEqual(E.name_similarity("Rahman Traders Ltd", "রহমান ট্রেডার্স লিমিটেড"), 1.0)
        self.assertEqual(E.name_similarity("করিম এন্টারপ্রাইজ", "Karim Enterprise"), 1.0)
        self.assertGreaterEqual(E.name_similarity("সাদিয়া ফ্যাশন", "Sadia Fashion"), 0.9)

    def test_legal_suffixes_spelling_and_word_order(self):
        self.assertEqual(E.name_similarity("Md. Karim Enterprise", "Mohammad Karim Enterprises Ltd"), 1.0)
        self.assertEqual(E.name_similarity("Dhaka Fashion House", "Fashion House Dhaka"), 1.0)
        self.assertGreaterEqual(E.name_similarity("Hossain Electronics", "Hosain Electronic"), 0.9)

    def test_different_businesses_stay_apart(self):
        self.assertLess(E.name_similarity("Star Pharmacy", "Moon Pharmacy"), 0.7)
        self.assertLess(E.name_similarity("Alpha Bakery", "Alpha Motors"), 0.7)
        self.assertLess(E.name_similarity("Ma Traders", "Mamun Traders"), 0.6)
        self.assertEqual(E.name_similarity("", "Star"), 0.0)

    def test_transliteration_basics(self):
        self.assertEqual(E.transliterate("ঢাকা"), "dhaka")
        self.assertTrue(E.has_bangla("ঢাকা") and not E.has_bangla("Dhaka"))
        self.assertEqual(E.city_key("Dhaka"), E.city_key("ঢাকা"))


class AddressAndGeoTests(unittest.TestCase):
    def test_address_similarity(self):
        a = "House 12, Road 5, Dhanmondi, Dhaka"
        self.assertGreater(E.address_similarity(a, "12 Road 5 Dhanmondi"), 0.8)
        self.assertLess(E.address_similarity(a, "Plot 9, Sector 3, Uttara"), 0.2)
        self.assertEqual(E.address_similarity("", a), 0.0)

    def test_geohash_known_value_and_invalid(self):
        self.assertEqual(E.geohash(57.64911, 10.40744, 11), "u4pruydqqvj")
        self.assertEqual(E.geohash(None, 90), "")
        self.assertEqual(E.geohash(0, 0), "")


class ScoreTests(unittest.TestCase):
    A = {"business_name": "Rahman Traders Ltd", "city": "Dhaka", "address": "House 12, Road 5, Dhanmondi"}

    def test_exact_keys(self):
        s = E.score_pair({**self.A, "website": "https://www.rahman.com.bd"}, {"business_name": "X", "website": "rahman.com.bd/"})
        self.assertEqual((s.level, s.confidence), (E.EXACT, 1.0))
        s = E.score_pair({"source_connector": "C1", "external_id": "9"}, {"source_connector": "C1", "external_id": "9"})
        self.assertEqual(s.reasons, ["Same source record"])

    def test_same_phone_with_different_name_is_only_flagged(self):
        s = E.score_pair({"business_name": "Alpha Bakery", "phone": "01711-123456"},
                         {"business_name": "Zed Garments", "phone": "+8801711123456"})
        self.assertEqual(s.level, E.FUZZY)
        self.assertIn("Names differ", " ".join(s.reasons))

    def test_switchboard_phone_with_medium_name_similarity_is_not_exact(self):
        a = {"business_name": "Rahman Textile Mills", "phone": "01711-123456"}
        b = {"business_name": "Rahman Pharmacy", "phone": "+8801711123456"}
        sim = E.name_similarity(a["business_name"], b["business_name"])
        self.assertGreaterEqual(sim, 0.5)
        self.assertLess(sim, E.PHONE_NAME_THRESHOLD)
        s = E.score_pair(a, b)
        self.assertEqual(s.level, E.FUZZY)
        self.assertLess(s.confidence, 1.0)
        self.assertIn("Same phone number", s.reasons)

    def test_same_phone_near_identical_name_is_still_exact(self):
        s = E.score_pair({"business_name": "Rahman Traders Ltd", "phone": "01711-123456"},
                         {"business_name": "Rahman Traders Limited", "phone": "+8801711123456"})
        self.assertEqual((s.level, s.confidence), (E.EXACT, 1.0))

    def test_same_phone_and_email_with_alike_names_is_exact(self):
        a = {"business_name": "Rahman Textile Mills", "phone": "01711123456", "email": "Info@rahman.com"}
        b = {"business_name": "Rahman Pharmacy", "phone": "01711123456", "email": "info@rahman.com"}
        self.assertEqual(E.score_pair(a, b).level, E.EXACT)
        b["email"] = "other@rahman.com"
        self.assertEqual(E.score_pair(a, b).level, E.FUZZY)

    def test_same_domain_stays_exact_even_with_different_names(self):
        s = E.score_pair({"business_name": "A", "website": "acme.com", "phone": "01711123456"},
                         {"business_name": "B", "website": "www.acme.com", "phone": "01711123456"})
        self.assertEqual(s.level, E.EXACT)

    def test_fuzzy_bangla_english_with_reasons(self):
        b = {"business_name": "রহমান ট্রেডার্স লিমিটেড", "city": "ঢাকা", "address": "12 Road 5 Dhanmondi"}
        s = E.score_pair(self.A, b)
        self.assertEqual(s.level, E.FUZZY)
        self.assertGreaterEqual(s.confidence, E.STRONG_THRESHOLD)
        self.assertIn("Bangla and English spellings", s.reasons)
        self.assertLessEqual(s.confidence, 0.99)    # fuzzy never reaches 1.0

    def test_other_city_lowers_and_unlike_names_are_none(self):
        other = {**self.A, "city": "Chattogram", "address": "Agrabad"}
        same = E.score_pair(self.A, dict(self.A))
        self.assertLess(E.score_pair(self.A, other).confidence, same.confidence)
        self.assertEqual(E.score_pair(self.A, {"business_name": "Moon Pharmacy", "city": "Dhaka"}).level, "none")


class BlockingTests(unittest.TestCase):
    def test_bucket_shared_for_alike_and_not_for_unrelated(self):
        a = {"business_name": "Rahman Traders Ltd", "city": "Dhaka"}
        b = {"business_name": "রহমান ট্রেডার্স", "city": "ঢাকা"}
        c = {"business_name": "Moon Pharmacy", "city": "Sylhet"}
        self.assertTrue(E.blocking_keys(a) & E.blocking_keys(b))
        self.assertFalse(E.blocking_keys(a) & E.blocking_keys(c))

    def test_phone_buckets_ignore_prefix_style(self):
        self.assertTrue(E.blocking_keys({"phone": "01711-123456"}) & E.blocking_keys({"phone": "+880 1711 123456"}))

    def test_rank_candidates_only_scores_bucket_mates(self):
        pool = [{"name": f"P{i}", "business_name": f"Unrelated Shop {i * 7919}", "city": "Dhaka"} for i in range(50)]
        pool.append({"name": "HIT", "business_name": "রহমান ট্রেডার্স", "city": "ঢাকা", "address": "Road 5 Dhanmondi"})
        got = E.rank_candidates({"business_name": "Rahman Traders Limited", "city": "Dhaka"}, pool)
        self.assertEqual([c.name for c in got], ["HIT"])
        self.assertTrue(got[0].reasons)
        self.assertEqual(E.rank_candidates({"business_name": "Rahman Traders", "city": "Dhaka"}, pool, exclude="HIT"), [])

    def test_find_duplicate_pairs_marks_later_row_once(self):
        rows = [{"name": "A", "business_name": "Karim Enterprise", "city": "Dhaka"},
                {"name": "B", "business_name": "করিম এন্টারপ্রাইজ", "city": "Dhaka"},
                {"name": "C", "business_name": "Other Co", "city": "Dhaka"}]
        pairs = E.find_duplicate_pairs(rows)
        self.assertEqual([(p[0], p[1]) for p in pairs], [("B", "A")])


class MergePlanTests(unittest.TestCase):
    def test_fill_union_and_never_overwrite(self):
        survivor = {"name": "S", "email": "keep@x.com", "phone": "", "tags": "vip", "sources_seen": "maps",
                    "provenance_json": '{"email": {"source": "a"}}', "review_notes": "mine", "do_not_contact": 0}
        loser = {"name": "L", "email": "other@x.com", "phone": "+8801711123456", "tags": "vip, eid", "sources_seen": "maps\nyp",
                 "provenance_json": '{"email": {"source": "b"}, "phone": {"source": "b"}}', "review_notes": "call back",
                 "crm_lead": "LEAD-1", "do_not_contact": 1}
        plan = E.plan_merge(survivor, loser)["set"]
        self.assertNotIn("email", plan)
        self.assertEqual(plan["phone"], "+8801711123456")
        self.assertEqual(plan["tags"], "vip, eid")
        self.assertEqual(plan["sources_seen"], "maps\nyp")
        self.assertIn("[From L] call back", plan["review_notes"])
        self.assertTrue(plan["review_notes"].startswith("mine"))
        self.assertIn('"phone"', plan["provenance_json"])
        self.assertIn('"a"', plan["provenance_json"])           # survivor's provenance wins per field
        self.assertEqual((plan["crm_lead"], plan["do_not_contact"]), ("LEAD-1", 1))   # opt-out is never lost

    def test_undo_plan_keeps_later_edits(self):
        log = {"before": {"phone": "", "tags": "vip"}, "after": {"phone": "+880", "tags": "vip, eid"}}
        got = E.plan_undo(log, {"phone": "+880", "tags": "vip, eid, hot"})
        self.assertEqual((got["restore"], got["kept"]), ({"phone": ""}, ["tags"]))


if __name__ == "__main__":
    unittest.main()
