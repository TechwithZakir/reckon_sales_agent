"""Lead Agent round 2 (LA-001..LA-024): static checks of the fixes, plus the pure rules. No bench needed."""
import csv
import pathlib
import re
import unittest

from reckon_sales_agent import limits_math, prospect_rules
from reckon_sales_agent.leadimport import clean

APP = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
DOCTYPES = APP / "reckon_sales_agent" / "doctype"


def read(*parts):
    return pathlib.Path(APP, *parts).read_text("utf-8")


def page(name, ext="js"):
    return (PAGES / name / f"{name}.{ext}").read_text("utf-8")


class ImportRules(unittest.TestCase):
    MAP = ["business_name", "email", "website"]

    def lead(self, name, email="a@example.com", site=""):
        return clean.clean_row([name, email, site], self.MAP, 2)

    def test_angle_brackets_in_a_name_are_refused_at_import(self):  # LA-002
        self.assertEqual(self.lead("<b>Acme</b>").error, clean.BAD_NAME)
        self.assertEqual(self.lead("Acme Ltd").error, "")

    def test_a_script_address_is_not_a_website(self):  # LA-013
        for bad in ("javascript:alert(1)", "data:text/html,x", "mailto:a@b.com"):
            lead = self.lead("Acme", email="", site=bad)
            self.assertEqual(lead.website, "", bad)
        self.assertEqual(self.lead("Acme", site="example.com:8080").website, "https://example.com")


class ProspectRules(unittest.TestCase):
    def test_names(self):  # LA-014
        self.assertEqual(prospect_rules.check_name("Acme Ltd"), "")
        self.assertEqual(prospect_rules.check_name("a<b"), prospect_rules.NAME_SIGNS)
        self.assertEqual(prospect_rules.check_name("x" * 141), prospect_rules.NAME_LONG)
        self.assertEqual(prospect_rules.check_name("x" * 140), "")

    def test_website_scheme(self):  # LA-013
        self.assertEqual(prospect_rules.check_website("javascript:alert(1)"), prospect_rules.WEBSITE_SCHEME)
        self.assertEqual(prospect_rules.check_website("ftp://x.com"), prospect_rules.WEBSITE_SCHEME)
        self.assertEqual(prospect_rules.check_website("example.com"), "")
        self.assertEqual(prospect_rules.check_website("https://example.com"), "")

    def test_the_controller_uses_the_rules_and_refuses_a_bad_email(self):
        src = read("reckon_sales_agent", "doctype", "sales_prospect", "sales_prospect.py")
        self.assertIn("prospect_rules.check_name", src)
        self.assertIn("prospect_rules.EMAIL_BAD", src)
        self.assertNotIn("normalize_email(self.email) or None", src)  # no silent erasing

    def test_suppression_reason_is_checked_in_plain_words(self):  # LA-016
        src = read("reckon_sales_agent", "doctype", "sales_suppression_entry", "sales_suppression_entry.py")
        self.assertIn("Choose a reason from the list", src)


class AiPause(unittest.TestCase):
    def test_provider_text_never_reaches_the_screen(self):  # LA-021
        self.assertIn("key is not valid", limits_math.plain_ai_pause("invalid x-api key"))
        self.assertIn("no credit", limits_math.plain_ai_pause("Your credit balance is too low"))
        self.assertNotIn("x-api", limits_math.plain_ai_pause("something odd"))


class ReviewQueue(unittest.TestCase):
    src = page("sales_review")

    def test_no_inline_styles_and_theme_focus_ring(self):  # LA-022
        self.assertNotIn("style=", self.src)
        self.assertNotIn("#2b6cb0", self.src)
        self.assertIn("var(--aura-accent, var(--primary))", self.src)

    def test_defer_and_research_ask_first(self):  # LA-003
        for action in ("defer", "research"):
            self.assertRegex(self.src, rf'action === "{action}"\) \{{\s*confirmFirst')

    def test_tab_is_in_the_address(self):  # LA-004
        self.assertIn('frappe.set_route("sales-agent", "sales-review")', self.src)
        self.assertIn("ro.tab", self.src)

    def test_empty_search_and_plurals_and_dialogs(self):  # LA-005, LA-007, LA-009
        self.assertIn("No prospects match these filters", self.src)
        self.assertIn('__("Reject this prospect?")', self.src)
        self.assertIn('__("Reject {0} prospects?"', self.src)
        for label in ("Add tag", "Assign owner", "Add to campaign", "Add to list"):
            self.assertIn(f'__("{label}")', self.src)
        self.assertIn("Nothing selected", self.src)
        self.assertNotIn('__("Do it")', self.src)

    def test_title_follows_the_sidebar(self):  # LA-011, LA-024
        self.assertIn('set_title(__("Review new leads"))', self.src)
        self.assertIn('"title": "Review new leads"', page("sales_review", "json"))


class OtherPages(unittest.TestCase):
    def test_coverage_map_uses_theme_colours(self):  # LA-018, LA-022
        js = page("prospect_map")
        self.assertNotRegex(js, r"#[0-9a-fA-F]{6}")
        self.assertNotIn("style=", js)
        for level in range(5):
            self.assertIn(f"cov-l{level}", js)
        self.assertIn('set_title(__("Coverage map"))', js)

    def test_no_hard_coded_colours_in_lead_pages(self):  # LA-022
        for name in ("lead_finder", "sales_analytics", "capture_studio"):
            css = page(name, "css")
            self.assertNotRegex(css, r"#[0-9a-fA-F]{3,6}\b", name)
            self.assertNotRegex(css, r"rgba?\(", name)
        self.assertNotRegex(page("lead_finder"), r'style="')

    def test_analytics_uses_aura_tokens(self):
        css = page("sales_analytics", "css")
        for token in ("--aura-surface", "--aura-text", "--aura-line", "--aura-accent"):
            self.assertIn(token, css)

    def test_analytics_labels_leave_room(self):  # LA-020
        js = page("sales_analytics")
        self.assertIn("const narrow = W < 520", js)

    def test_finder_explains_a_disabled_continue(self):  # LA-012
        js = page("lead_finder")
        self.assertIn("Choose and set up a source first", js)
        self.assertIn('"title": "Find customers"', page("lead_finder", "json"))

    def test_data_protection_layout_and_focus(self):  # LA-023, LA-022
        js = page("data_protection")
        self.assertNotIn("style=", js)
        self.assertIn("dp-days-grid", js)
        self.assertNotIn("#2b6cb0", js)

    def test_capture_studio(self):  # LA-001, LA-007, LA-008
        css, js = page("capture_studio", "css"), page("capture_studio")
        self.assertIn(".cap-u8.cap-u8 { flex-wrap: wrap; }", css)
        self.assertIn('__("Import 1 row")', js)
        self.assertIn("1 email address looks wrong", js)
        self.assertIn("rsa-field-error", js)
        self.assertIn('"title": "Signup forms and lists"', page("capture_studio", "json"))

    def test_list_titles_follow_the_sidebar(self):  # LA-015, LA-017
        for folder, title in (("sales_prospect", "All leads and contacts"), ("sales_suppression_entry", "Do-not-contact list"),
                              ("sales_discovery_campaign", "Lead searches"), ("sales_qualification", "Lead scores"),
                              ("sales_campaign_member", "People in campaigns")):
            self.assertIn(f'set_title(__("{title}"))', read("reckon_sales_agent", "doctype", folder, f"{folder}_list.js"))
            # LA-025: add to the shared list settings of rsa_lists.js (intro line, hidden ID column), never replace them
            src = read("reckon_sales_agent", "doctype", folder, f"{folder}_list.js")
            self.assertRegex(src, r'frappe\.listview_settings\["[^"]+"\] = frappe\.listview_settings\["[^"]+"\] \|\| \{\}')
            self.assertIn("previousOnload.call(this, listview)", src)
        prospect = read("reckon_sales_agent", "doctype", "sales_prospect", "sales_prospect_list.js")
        self.assertRegex(prospect, r"qualification_status\(value\) \{\s*if \(!value\) return \"\"")

    def test_buttons_use_the_sidebar_names(self):  # LA-026, round 4 buttons on Home and the Studios
        P = APP / "reckon_sales_agent" / "page"
        home = (P / "sales_agent" / "sales_agent.js").read_text("utf-8")
        self.assertIn('add_inner_button(__("Find customers")', home)
        self.assertIn('add_inner_button(__("Review new leads")', home)
        for studio in ("campaign_studio", "automation_studio"):
            src = (P / studio / f"{studio}.js").read_text("utf-8")
            self.assertIn('add_inner_button(__("Signup forms and lists")', src)
            self.assertNotIn('add_inner_button(__("Capture Studio")', src)

    def test_page_json_modified_was_bumped(self):  # asset version
        for name in ("sales_review", "capture_studio", "lead_finder", "prospect_map", "data_protection", "sales_analytics"):
            self.assertRegex(page(name, "json"), r'"modified": "2026-12-17')

    def test_tag_check(self):  # LA-010
        src = read("api_v1_leadqueue.py")
        self.assertIn("check_tag_text(options.get", src)
        self.assertTrue(re.search(r"def check_tag_text", src))


class Bangla(unittest.TestCase):
    def test_staged_rows_are_complete_and_keep_placeholders(self):
        rows = list(csv.reader((APP / "translations" / "lead_r2_bn.csv").read_text("utf-8").splitlines()))
        self.assertGreater(len(rows), 20)
        for en, bn in rows:
            self.assertTrue(bn.strip(), en)
            self.assertEqual(sorted(re.findall(r"\{\d+\}", en)), sorted(re.findall(r"\{\d+\}", bn)), en)


if __name__ == "__main__":
    unittest.main()
