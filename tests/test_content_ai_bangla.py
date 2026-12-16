"""Bangla-aware text rules: visible length, hashtags that keep their vowel signs, length and hashtag findings."""
import unittest

from content_ai_world import ai, ctx

from reckon_sales_agent.content_studio.ai.rules import rule_findings
from reckon_sales_agent.content_studio.ai.service import clean_tags
from reckon_sales_agent.content_studio.ai.text import clean_tag, visible_length


def codes(findings):
    return {f.code for f in findings}


class VisibleLengthTests(unittest.TestCase):
    def test_conjuncts_and_vowel_signs_are_not_extra_letters(self):
        self.assertEqual(visible_length("বিদ্যালয়"), 4)       # ব, দ্য, ল, য়
        self.assertEqual(visible_length("বাংলা"), 2)          # ব, ল (ং and া are marks)
        self.assertGreater(len("বিদ্যালয়"), visible_length("বিদ্যালয়"))
        self.assertEqual(visible_length("Hello"), 5)
        self.assertEqual(visible_length(""), 0)

    def test_joiners_do_not_count(self):
        self.assertEqual(visible_length("ক‌খ"), 2)


class HashtagTests(unittest.TestCase):
    def test_bangla_tags_keep_their_vowel_signs_and_conjuncts(self):
        self.assertEqual(clean_tag("#বাংলাদেশ"), "বাংলাদেশ")
        self.assertEqual(clean_tag("শীতের অফার"), "শীতের_অফার")
        self.assertEqual(clean_tag("বিদ্যালয়-২০২৬"), "বিদ্যালয়_২০২৬")

    def test_joiners_symbols_and_number_only_tags_are_dropped(self):
        self.assertEqual(clean_tag("ক‌খ"), "কখ")
        self.assertEqual(clean_tag("সেল!!!"), "সেল")
        self.assertEqual(clean_tag("2026"), "")
        self.assertEqual(clean_tag("১২৩"), "")
        self.assertEqual(clean_tag("###"), "")

    def test_clean_tags_dedupes_caps_and_prefixes(self):
        self.assertEqual(clean_tags(["বাংলা", "বাংলা", "Eid", "ঢাকা"], "instagram", 3), ("#বাংলা", "#Eid", "#ঢাকা"))

    def test_a_bangla_hashtag_survives_the_whole_writer(self):
        service, _, _ = ai([{"caption": "শীতের কম্বল এসেছে।", "hashtags": ["#শীতের_অফার", "বিদ্যালয়"]}])
        draft = service.write_variant(ctx(language="Bangla"), "instagram", "winter", "Bangla")
        self.assertEqual(draft.hashtags, ("#শীতের_অফার", "#বিদ্যালয়"))


class FindingTests(unittest.TestCase):
    def test_hard_limit_counts_code_points_like_the_platform(self):
        text = "ক" * 281
        self.assertIn("too_long", codes(rule_findings(text, "x", ctx(), language="Bangla")))
        self.assertNotIn("too_long", codes(rule_findings("ক" * 280, "x", ctx(), language="Bangla")))

    def test_see_more_uses_visible_letters_so_a_marked_text_is_not_overcounted(self):
        # 'বিদ্যালয়' is 9 code points but 4 visible letters.
        text = "বিদ্যালয় " * 60
        self.assertGreater(len(text), 477)
        self.assertLess(visible_length(text), 477)
        self.assertNotIn("see_more", codes(rule_findings(text, "facebook", ctx(), language="Bangla")))
        self.assertIn("see_more", codes(rule_findings("ক" * 600, "facebook", ctx(), language="Bangla")))

    def test_joiner_inside_a_typed_hashtag_is_a_warning(self):
        found = rule_findings("শীত", "instagram", ctx(), ["#ক‌খ"], language="Bangla")
        self.assertIn("hashtag_joiner", codes(found))

    def test_bangla_digit_prices_still_match_facts(self):
        self.assertNotIn("unbacked_price", codes(rule_findings("কম্বল ১,২০০ টাকা", "facebook", ctx(), language="Bangla")))


if __name__ == "__main__":
    unittest.main()
