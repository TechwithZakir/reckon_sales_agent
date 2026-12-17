"""Round 2 fixes for the Sales Agent core pages (SA-001..SA-025): double submit, plain errors, counts, plurals, theme."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = ROOT / "reckon_sales_agent" / "page"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_fix_plural():
    src = read(ROOT / "agents" / "orchestrator.py")
    start, end = src.index("_COUNT_S"), src.index("def plan(")
    ns = {"re": re}
    exec("from __future__ import annotations\n" + src[start:end], ns)  # the two helpers are pure: no frappe needed
    return ns["fix_plural"]


class PluralTest(unittest.TestCase):
    def test_singular_and_plural(self):
        fix = load_fix_plural()
        self.assertEqual(fix("1 lead(s) need your decision."), "1 lead needs your decision.")
        self.assertEqual(fix("24 lead(s) need your decision."), "24 leads need your decision.")
        self.assertEqual(fix("1 connected account(s) stopped working; posts wait."), "1 connected account stopped working; posts wait.")
        self.assertEqual(fix("1 approved lead(s) have a website but no email."), "1 approved lead has a website but no email.")
        self.assertEqual(fix("nothing to change"), "nothing to change")

    def test_no_leftover_marker_in_steps(self):
        src = read(ROOT / "agents" / "orchestrator.py")
        self.assertIn("step.title, step.detail = fix_plural(step.title), fix_plural(step.detail)", src)


class DoubleSubmitTest(unittest.TestCase):
    def test_media_make_guarded(self):
        js = read(PAGES / "media_studio" / "media_studio.js")
        self.assertIn("if (this.making) return;", js)
        self.assertIn("frappe.confirm(e(text), go, free)", js)

    def test_extension_connection_guarded(self):
        js = read(PAGES / "lead_capture_tokens" / "lead_capture_tokens.js")
        self.assertIn("if (this.issuing) return;", js)
        self.assertIn("this.issuing = false;", js)
        self.assertIn('/[<>]/.test(name)', js)

    def test_errors_are_inline(self):
        for page, name in (("media_studio", "media_studio.js"), ("video_studio", "video_studio.js")):
            js = read(PAGES / page / name)
            self.assertIn("fieldError(", js)
            self.assertNotIn("frappe.msgprint(__(\"Describe", js)
        self.assertIn("Keep the description under 4,000 characters.", read(PAGES / "video_studio" / "video_studio.js"))


class WordingTest(unittest.TestCase):
    def test_one_word_for_rejecting(self):
        for path in (ROOT / "public" / "js" / "rsa_media.js", ROOT / "public" / "js" / "rsa_video.js", PAGES / "approval_inbox" / "approval_inbox.js"):
            self.assertNotIn("Do not approve", read(path), path.name)

    def test_money_has_no_stray_space(self):
        self.assertNotIn("format_currency", read(PAGES / "media_studio" / "media_studio.js"))
        self.assertNotIn("format_currency", read(PAGES / "video_studio" / "video_studio.js"))
        self.assertIn("Intl.NumberFormat", read(ROOT / "public" / "js" / "rsa_media.js"))

    def test_page_titles_match_sidebar(self):
        self.assertIn('title: __("Get started")', read(PAGES / "sales_setup" / "sales_setup.js"))
        self.assertIn("function sync_title", read(ROOT / "public" / "js" / "rsa_help.js"))


class IntegrationsCountTest(unittest.TestCase):
    def test_tiles_and_chips_use_one_list(self):
        js = read(PAGES / "sales_channels" / "sales_channels.js")
        self.assertEqual(js.count("all_tiles(d)"), 2)  # the hero tiles and the filter chips read the same list
        self.assertNotIn("INTEGRATIONS.filter((i) => !i.platform)", js)
        self.assertNotIn("account(s)", js)


class HelperCacheTagTest(unittest.TestCase):
    """The pages load rsa_media.js / rsa_video.js with a ?v= tag; changing the helpers needs a new tag or browsers keep the old copy."""

    def test_pages_do_not_use_the_stale_tag(self):
        for page in ("approval_inbox", "drive_connection", "media_studio", "video_studio"):
            js = read(PAGES / page / f"{page}.js")
            self.assertNotIn("20261213a", js, page)


class MeetingDialogTest(unittest.TestCase):
    def test_new_meeting_dialog_has_no_frappe_missing_values_popup(self):
        js = read(PAGES / "sales_meetings" / "sales_meetings.js")
        start = js.index("new_meeting() {")
        block = js[start:js.index("details(name)", start)]
        self.assertNotIn("reqd:", block)
        self.assertNotIn("mandatory_depends_on", block)
        self.assertIn("Choose the lead this meeting is with.", block)
        self.assertNotIn("set_description(msg)", block)  # a Datetime field replaces its description with the time zone


class ThemeTest(unittest.TestCase):
    PAGES = ("sales_agent", "sales_meetings", "media_studio", "video_studio", "drive_connection", "sales_channels", "operations_dashboard", "lead_capture_tokens")
    HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")

    def test_no_bare_colours_in_page_css(self):
        for page in self.PAGES:
            for css in (PAGES / page).glob("*.css"):
                for n, line in enumerate(read(css).splitlines(), 1):
                    stripped = re.sub(r"var\(--[\w-]+,\s*(?:var\([^)]*\)|[^)]*)\)", "", line)
                    stripped = re.sub(r"^\s*--[\w-]+:[^;]*;", "", stripped)
                    self.assertIsNone(self.HEX.search(stripped), f"{css.name}:{n} uses a fixed colour: {line.strip()[:90]}")
                    self.assertNotIn("rgba(", stripped, f"{css.name}:{n}")


if __name__ == "__main__":
    unittest.main()
