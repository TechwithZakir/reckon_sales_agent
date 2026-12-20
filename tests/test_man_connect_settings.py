"""Integrations panel: a browser's saved sign-in must not fill plain settings boxes.

Found in the user-manual UI pass: five settings (AI model, Twilio Messaging Service SID, ARI user, Caller ID) held the
user name "Administrator" that a browser had filled in next to a secret-key box and the Save button then stored.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
JS = (ROOT / "reckon_sales_agent/reckon_sales_agent/page/sales_channels/sales_channels.js").read_text(encoding="utf-8")


class NoBrowserFill(unittest.TestCase):
    def fields_function(self):
        start = JS.index("\t\tfields(list, source")
        return JS[start:JS.index("\t\ttracking_section()", start)]

    def test_plain_text_number_and_textarea_boxes_turn_autofill_off(self):
        body = self.fields_function()
        for kind in (r'<input class="form-control" data-f=', r'<input class="form-control" type="number"', r'<textarea class="form-control"'):
            line = next(x for x in body.splitlines() if re.search(kind, x))
            self.assertIn("${NOFILL}", line, kind)

    def test_the_off_switch_covers_the_common_password_managers(self):
        m = re.search(r"const NOFILL = '([^']+)'", JS)
        self.assertTrue(m)
        for token in ('autocomplete="off"', "data-lpignore", "data-1p-ignore"):
            self.assertIn(token, m.group(1))

    def test_secret_boxes_still_never_get_a_saved_password(self):
        self.assertIn('type="password" autocomplete="new-password"', JS)


if __name__ == "__main__":
    unittest.main()
