"""Help Center SEO: canonical, hreflang, noindex, JSON-LD and sitemap output (CA4). Pure."""
import json
import unittest
import xml.etree.ElementTree as ET

from reckon_sales_agent.conversations.helpcenter import seo
from reckon_sales_agent.conversations.helpcenter.strings import STRINGS, strings_for

BASE = "https://crm.example.com"


class Meta(unittest.TestCase):
    def meta(self, **kw):
        args = dict(base_url=BASE, portal="acme", locale="en", kind="article", title="Refunds", description="How refunds work",
                    slug="refunds", site_name="Acme Help", translations={"en": "refunds", "bn": "ফেরত"})
        args.update(kw)
        return seo.page_meta(**args)

    def test_canonical_and_alternates(self):
        m = self.meta()
        self.assertEqual(m["canonical"], f"{BASE}/help/acme/en/a/refunds")
        langs = {a["hreflang"]: a["href"] for a in m["alternates"]}
        self.assertEqual(set(langs), {"en", "bn", "x-default"})
        self.assertIn("%", langs["bn"])      # the Bangla slug is percent-encoded
        self.assertEqual(langs["x-default"], langs["en"])

    def test_single_language_points_only_at_itself(self):
        alternates = self.meta(translations={"en": "refunds"})["alternates"]
        self.assertEqual([a["hreflang"] for a in alternates], ["en"])

    def test_robots(self):
        self.assertEqual(self.meta()["robots"], "index, follow")
        self.assertEqual(self.meta(noindex=True)["robots"], "noindex, nofollow")

    def test_noindex_pages_have_no_structured_data(self):
        self.assertEqual(self.meta(noindex=True)["json_ld"], [])

    def test_article_and_faq_json_ld(self):
        m = self.meta(faq_text="You get your money back in 7 days.")
        kinds = [json.loads(b)["@type"] for b in m["json_ld"]]
        self.assertEqual(kinds, ["Article", "FAQPage"])

    def test_title_and_description_are_clipped(self):
        m = self.meta(title="T" * 500, description="D" * 900)
        self.assertLessEqual(len(m["description"]), seo.MAX_DESCRIPTION)
        self.assertLessEqual(len(m["og"]["og:title"]), seo.MAX_TITLE)

    def test_json_ld_cannot_close_the_script_tag(self):
        text = seo.json_ld({"name": "</script><script>alert(1)</script>", "x": "a&b"})
        self.assertNotIn("<", text)
        self.assertNotIn("&", text)
        self.assertEqual(json.loads(text)["name"], "</script><script>alert(1)</script>")

    def test_unknown_page_kind(self):
        with self.assertRaises(ValueError):
            seo.path_for("acme", "en", "bogus")


class Feeds(unittest.TestCase):
    def test_sitemap_is_valid_xml_with_escaped_urls(self):
        xml = seo.sitemap_xml(BASE, "acme", [{"locale": "en", "kind": "home", "slug": None, "modified": None},
                                             {"locale": "bn", "kind": "article", "slug": "a&b<c>", "modified": "2026-12-14 10:00:00"}])
        root = ET.fromstring(xml)
        locs = [e.text for e in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertEqual(len(locs), 2)
        self.assertTrue(all(loc.startswith(BASE + "/help/acme") for loc in locs))
        self.assertNotIn("<c>", xml)

    def test_robots(self):
        self.assertIn("Disallow: /\n", seo.robots_txt(BASE, "acme", True))
        self.assertNotIn("Disallow", seo.robots_txt(BASE, "acme", False))
        self.assertIn("Sitemap:", seo.robots_txt(BASE, "acme", False))


class Strings(unittest.TestCase):
    def test_both_languages_have_the_same_keys(self):
        self.assertEqual(set(STRINGS["en"]), set(STRINGS["bn"]))

    def test_unknown_language_falls_back_to_english(self):
        self.assertEqual(strings_for("fr")["search_button"], STRINGS["en"]["search_button"])


if __name__ == "__main__":
    unittest.main()
