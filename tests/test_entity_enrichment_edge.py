"""LA-ENR regression tests: edge cases of normalisation, entity resolution and enrichment merge."""
import unittest

from reckon_sales_agent.discovery import entity as E
from reckon_sales_agent.discovery.normalize import (
    normalize_domain,
    normalize_email,
    normalize_phone,
)
from reckon_sales_agent.enrichment.email_check import check_email
from reckon_sales_agent.enrichment.merge import canonical


class PhoneEdgeTests(unittest.TestCase):
    def test_formats_of_one_mobile_agree(self):
        for raw in ("+880 1711-123456", "8801711123456", "01711123456", "1711123456", "0088 01711123456"):
            self.assertEqual(normalize_phone(raw), "+8801711123456", raw)

    def test_bangla_digits(self):
        self.assertEqual(normalize_phone("০১৭১১১২৩৪৫৬"), "+8801711123456")

    def test_extension_and_second_number_are_not_glued_on(self):
        self.assertEqual(normalize_phone("+8801711123456 ext 5"), "+8801711123456")
        self.assertEqual(normalize_phone("017 1112 3456, 01811000000"), "+8801711123456")

    def test_landline_with_area_code(self):
        self.assertEqual(normalize_phone("02-9661234"), "+88029661234")
        self.assertEqual(normalize_phone("+88 02 9661234"), "+88029661234")

    def test_empty_none_and_very_long(self):
        self.assertEqual(normalize_phone(None), "")
        self.assertEqual(normalize_phone(""), "")
        self.assertEqual(normalize_phone("9" * 500), "")
        self.assertEqual(normalize_phone("x" * 500), "")


class DomainEdgeTests(unittest.TestCase):
    def test_www_case_dot_port(self):
        self.assertEqual(normalize_domain("WWW.Acme.com."), "acme.com")
        self.assertEqual(normalize_domain("www.www.acme.com"), "acme.com")
        self.assertEqual(normalize_domain("acme.com:8080/x"), "acme.com")
        self.assertEqual(normalize_domain("shop.acme.com"), "shop.acme.com")

    def test_junk_and_empty(self):
        for raw in (None, "", "http://", "www.", "a b.com"):
            self.assertEqual(normalize_domain(raw), "", repr(raw))

    def test_platform_subdomains_are_not_a_business_domain(self):
        for raw in ("web.facebook.com/acme", "fb.com/acme", "bd.linkedin.com/in/x", "x.com/acme", "tiktok.com/@a",
                    "linktr.ee/a", "l.facebook.com/l.php"):
            self.assertEqual(normalize_domain(raw), "", raw)

    def test_marketplace_and_builder_root_is_shared_but_a_subdomain_is_one_shop(self):
        self.assertEqual(normalize_domain("https://daraz.com.bd/shop/a"), "")
        self.assertEqual(normalize_domain("acme.wixsite.com/site"), "acme.wixsite.com")
        self.assertEqual(normalize_domain("wixsite.com/b"), "")


class EmailEdgeTests(unittest.TestCase):
    def test_case_trailing_dot_and_empty(self):
        self.assertEqual(normalize_email("  INFO@Acme.com. "), "info@acme.com")
        self.assertEqual(normalize_email(None), "")
        self.assertEqual(normalize_email("a@@b.com"), "")

    def test_plus_tag_is_one_mailbox_for_comparison_but_stored_as_typed(self):
        self.assertEqual(normalize_email("A+Promo@Gmail.com"), "a+promo@gmail.com")
        self.assertEqual(canonical("email", "A+Promo@Gmail.com"), canonical("email", "a@gmail.com"))

    def test_role_mailbox_with_tag_is_still_role(self):
        self.assertTrue(check_email("INFO+x@acme.com").is_role)


class SharedIdentityTests(unittest.TestCase):
    def test_two_facebook_pages_never_merge(self):
        s = E.score_pair({"business_name": "Alpha Bakery", "website": "https://web.facebook.com/alpha"},
                         {"business_name": "Beta Tailors", "website": "fb.com/beta"})
        self.assertEqual(s.level, "none")

    def test_two_marketplace_shops_never_merge(self):
        s = E.score_pair({"business_name": "Alpha Bakery", "website": "https://daraz.com.bd/shop/alpha"},
                         {"business_name": "Beta Tailors", "website": "daraz.com.bd/shop/beta"})
        self.assertEqual(s.level, "none")

    def test_stored_domain_field_is_folded_too(self):
        s = E.score_pair({"business_name": "Acme", "domain": "WWW.Acme.com."},
                         {"business_name": "Acme Ltd", "website": "https://acme.com/"})
        self.assertEqual((s.level, s.confidence), ("exact", 1.0))
        self.assertIn("domain:acme.com", E.blocking_keys({"domain": "WWW.Acme.com."}))

    def test_shared_role_email_alone_is_not_a_match(self):
        s = E.score_pair({"business_name": "Alpha Bakery", "email": "info@gmail.com"},
                         {"business_name": "Beta Tailors", "email": "info@gmail.com"})
        self.assertEqual(s.level, "none")

    def test_phone_formats_match_but_different_names_only_flagged(self):
        s = E.score_pair({"business_name": "Alpha Bakery", "phone": "01711123456"},
                         {"business_name": "Zed Tailors", "phone": "+880 1711 123456"})
        self.assertEqual(s.level, E.FUZZY)


class NameEdgeTests(unittest.TestCase):
    def test_legal_word_variants_fold_together(self):
        for a, b in (("Acme Ltd.", "ACME Limited"), ("Acme Pvt. Ltd", "Acme Private Limited"),
                     ("Acme & Sons", "Acme and Sons"), ("আকমে লিমিটেড", "Akme Ltd")):
            self.assertEqual(E.name_similarity(a, b), 1.0, (a, b))

    def test_mixed_script_name(self):
        self.assertGreaterEqual(E.name_similarity("Rahim রহিম Traders", "Rahim Rohim Enterprise"), 0.8)

    def test_only_legal_words_or_empty_never_match(self):
        for a, b in (("Ltd", "Limited"), ("", "x"), (None, None), ("Shop", "Store")):
            self.assertEqual(E.name_similarity(a, b), 0.0, (a, b))

    def test_confusable_letters_and_invisible_characters(self):
        self.assertEqual(E.name_similarity("Аcme", "Acme"), 1.0)        # Cyrillic A
        self.assertEqual(E.name_similarity("Αcme Ltd", "Acme"), 1.0)    # Greek Alpha
        self.assertEqual(E.name_similarity("Ａcme\u200b Ltd", "Acme Ltd"), 1.0)

    def test_zero_width_joiner_does_not_split_a_bangla_word(self):
        self.assertEqual(E.name_tokens("র\u200dিয়াজ"), E.name_tokens("রিয়াজ"))

    def test_very_long_name_is_fast_and_finite(self):
        sim = E.name_similarity("Acme " * 2000, "Acme " * 2000)
        self.assertEqual(sim, 1.0)


class MergeUndoEdgeTests(unittest.TestCase):
    def test_nothing_to_merge_changes_nothing(self):
        plan = E.plan_merge({}, {})
        self.assertEqual(plan, {"set": {}, "before": {}})

    def test_blank_text_is_not_copied_and_counts_as_empty_on_survivor(self):
        plan = E.plan_merge({"phone": "  ", "email": "a@b.co"}, {"phone": "0171", "email": "  "})
        self.assertEqual(plan["set"], {"phone": "0171"})

    def test_merge_then_undo_restores_survivor_and_keeps_later_edit(self):
        survivor = {"name": "P-1", "phone": "", "tags": "a", "do_not_contact": 0, "review_notes": "mine"}
        loser = {"name": "P-2", "phone": "01711", "tags": "b", "do_not_contact": 1, "review_notes": "theirs"}
        plan = E.plan_merge(survivor, loser)
        after = dict(plan["set"])
        now = {**survivor, **after}
        self.assertEqual(now["do_not_contact"], 1)
        log = {"before": plan["before"], "after": after}
        now["tags"] = "a, b, later-edit"
        undo = E.plan_undo(log, now)
        self.assertEqual(undo["kept"], ["tags"])
        self.assertEqual(undo["restore"]["phone"], "")
        self.assertEqual(undo["restore"]["do_not_contact"], 0)

    def test_undo_with_empty_log(self):
        self.assertEqual(E.plan_undo({}, {}), {"restore": {}, "kept": []})


class EnrichmentCanonicalTests(unittest.TestCase):
    def test_social_host_variants_share_a_key(self):
        keys = {canonical("social_links", u) for u in
                ("https://www.facebook.com/Acme/", "https://m.facebook.com/acme", "web.facebook.com/acme?ref=x")}
        self.assertEqual(len(keys), 1)

    def test_website_on_a_platform_has_no_key(self):
        self.assertEqual(canonical("website", "https://facebook.com/acme"), "")

    def test_phone_and_none_like_values(self):
        self.assertEqual(canonical("phone", "০১৭১১১২৩৪৫৬"), "+8801711123456")
        self.assertEqual(canonical("email", ""), "")


if __name__ == "__main__":
    unittest.main()
