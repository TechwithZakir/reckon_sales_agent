"""Round 2 fixes for the campaign, automation, template and list screens: theme variables only, no inline static styles,
inline field errors, one-click-one-record buttons, keyboard-reachable wizard steps. Static checks, no bench."""
import csv
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
NAMES = ("campaign_studio", "capture_studio", "automation_studio", "sales_templates", "sales_setup")


def read(p):
    return Path(p).read_text(encoding="utf-8")


class CampaignListsRound2(unittest.TestCase):
    def test_css_has_no_hex_or_rgb_colours(self):
        for n in NAMES:
            css = read(PAGES / n / f"{n}.css")
            self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", css), [], n)

    def test_js_has_no_static_inline_styles(self):
        for n in NAMES:
            js = read(PAGES / n / f"{n}.js")
            for m in re.findall(r'style="([^"]*)"', js):
                self.assertIn("${", m, f"{n}: static inline style {m!r}")

    def test_no_hex_colour_in_page_scripts_except_public_form_default(self):
        for n in NAMES:
            js = read(PAGES / n / f"{n}.js")
            found = [h for h in re.findall(r"#[0-9a-fA-F]{6}\b", js) if h != "#4f46e5"]
            self.assertEqual(found, [], n)

    def test_messages_are_inline_not_popups(self):
        js = read(PAGES / "campaign_studio" / "campaign_studio.js")
        self.assertNotIn("frappe.msgprint(__(\"Give the", js)
        self.assertIn("rsa_field.error", js)
        for n in ("capture_studio", "automation_studio", "sales_templates"):
            self.assertIn("rsa_field.error", read(PAGES / n / f"{n}.js"))

    def test_save_buttons_ignore_a_second_click(self):
        self.assertGreaterEqual(read(PAGES / "campaign_studio" / "campaign_studio.js").count("rsa_field.once"), 2)
        self.assertEqual(read(PAGES / "capture_studio" / "capture_studio.js").count("rsa_field.once"), 2)
        self.assertIn("rsa_field.once", read(PAGES / "automation_studio" / "automation_studio.js"))
        self.assertIn("rsa_field.once", read(PAGES / "sales_templates" / "sales_templates.js"))
        self.assertIn("rsa_field", read(APP / "public" / "js" / "rsa_tables.js"))

    def test_wizard_steps_and_back_link_are_keyboard_reachable(self):
        js = read(PAGES / "campaign_studio" / "campaign_studio.js")
        self.assertIn('class="cst-w-goto"', js)
        self.assertEqual(len(re.findall(r'class="cst-link cst-(?:w-cancel|back)" href="#sales-agent/campaign-studio"', js)), 2)

    def test_editor_back_arrow_is_labelled_and_shortcuts_pause_in_dialogs(self):
        js = read(PAGES / "automation_studio" / "automation_studio.js")
        self.assertRegex(js, r'aut-back" title=.+aria-label=')
        self.assertIn('document.querySelector(".modal.show")', js)

    def test_new_strings_have_bangla(self):
        rows = list(csv.reader(open(APP / "translations" / "cl_r2_bn.csv", encoding="utf-8")))
        self.assertGreaterEqual(len(rows), 17)
        self.assertTrue(all(len(r) == 2 and r[0] and r[1] for r in rows))
        srcs = "".join(read(PAGES / n / f"{n}.js") for n in NAMES)
        for en, _ in rows[:13]:
            self.assertIn(en.replace('"', '\\"'), srcs + read(PAGES / "capture_studio" / "capture_studio.js"), en)

    def test_blank_records_are_refused(self):
        for d, field in (("sales_communication_event", "campaign"), ("sales_discovery_job", "discovery_campaign")):
            py = read(APP / "reckon_sales_agent" / "doctype" / d / f"{d}.py")
            self.assertIn("def validate", py)
            self.assertIn("is_blank_form_save", py)
            self.assertIn(field, py)
            self.assertIn("frappe.desk.form.save.savedocs", py)

    def test_blank_form_save_logic(self):
        import types
        for d in ("sales_communication_event", "sales_discovery_job"):
            src = read(APP / "reckon_sales_agent" / "doctype" / d / f"{d}.py")
            # run only the pure helper, without importing frappe
            head = src.split("class ")[0].replace("import frappe", "").replace("from frappe import _", "").replace(
                "from frappe.model.document import Document", "")
            ns = {}
            exec(head, ns)
            fn = ns["is_blank_form_save"]
            ident = ns["IDENTIFYING"][0]
            blank = types.SimpleNamespace(get=lambda k, default=None: default)
            filled = types.SimpleNamespace(get=lambda k, default=None, ident=ident: "X" if k == ident else default)
            self.assertTrue(fn(blank, "frappe.desk.form.save.savedocs"))
            self.assertFalse(fn(blank, "frappe.client.insert"))
            self.assertFalse(fn(filled, "frappe.desk.form.save.savedocs"))

if __name__ == "__main__":
    unittest.main()
