"""Every dialog on Chat and channels: Escape closes it, focus stays inside and returns to the opener, role and aria-modal set."""
import re
import unittest
from pathlib import Path

JS = (Path(__file__).parents[1] / "reckon_sales_agent/reckon_sales_agent/page/conversation_inboxes/conversation_inboxes.js").read_text(encoding="utf-8")


class Dialogs(unittest.TestCase):
    def test_no_dialog_is_shown_without_the_shared_helper(self):
        self.assertEqual(re.findall(r"\bdialog\.show\(\)", JS.replace("dialog.show();\n\t\t\tconst $wrap", "")), [])
        self.assertEqual(len(re.findall(r"new frappe\.ui\.Dialog\(", JS)), len(re.findall(r"this\.present\(dialog\)", JS)))

    def test_the_helper_sets_roles_closes_on_escape_traps_tab_and_restores_focus(self):
        helper = JS[JS.index("present(dialog) {"):JS.index("refresh() {")]
        for needle in ('role: "dialog"', '"aria-modal": "true"', 'ev.key === "Escape"', "dialog.hide()", 'ev.key !== "Tab"',
                       "last.focus()", "first.focus()", "hidden.bs.modal", "target.focus()"):
            self.assertIn(needle, helper)

    def test_the_opener_is_remembered_before_each_entry_point_goes_async(self):
        for name in ("add", "heldMessages", "settings"):
            body = JS[JS.index(f"\t\t{name}(") :]
            self.assertIn("this.remember();", body[:120], name)


if __name__ == "__main__":
    unittest.main()
