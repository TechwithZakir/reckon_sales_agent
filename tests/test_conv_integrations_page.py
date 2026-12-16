"""The Integrations page speaks plain Bangla and English: every visible string has a Bangla entry (static check)."""
import ast
import csv
import re
import unittest
from pathlib import Path

APP = Path(__file__).parents[1] / "reckon_sales_agent"
JS = APP / "reckon_sales_agent" / "page" / "sales_channels" / "sales_channels.js"
LIMITS = APP / "public" / "js" / "rsa_limits.js"


def bangla() -> set[str]:
    have = set()
    for p in (APP / "translations").glob("*bn*.csv"):
        with p.open(encoding="utf-8", newline="") as f:
            have |= {r[0] for r in csv.reader(f) if len(r) >= 2 and r[1].strip()}
    return have


def js_strings(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    found = re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"', text)
    return {s.replace('\\"', '"') for s in found}


class Translations(unittest.TestCase):
    def test_every_string_on_the_integrations_page_and_the_limits_block_has_bangla(self):
        have = bangla()
        missing = sorted(s for p in (JS, LIMITS) for s in js_strings(p) if s not in have)
        self.assertEqual(missing, [])

    def test_every_setup_step_and_reference_name_has_bangla(self):
        have = bangla()
        source = (APP / "agents" / "channel_guide.py").read_text(encoding="utf-8")
        steps = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Tuple) and len(node.elts) == 2 and isinstance(node.elts[0], ast.Constant) \
                    and isinstance(node.elts[0].value, str) and node.elts[0].value[:1].isupper() \
                    and not node.elts[0].value.startswith("http"):
                steps.add(node.elts[0].value)
        steps |= set(re.findall(r'\["([^"]+)", "https', source))
        steps |= {"Done.", "No setup steps for this integration.", "{0} of {1} steps done."}
        self.assertEqual(sorted(s for s in steps if s not in have), [])

    def test_the_server_tests_return_translated_text(self):
        source = (APP / "api_channels.py").read_text(encoding="utf-8")
        self.assertNotIn('"detail": f"', source)
        self.assertNotIn('"detail": "', source)


class Behaviour(unittest.TestCase):
    def test_errors_are_plain_and_the_old_chat_card_points_to_the_new_screen(self):
        text = JS.read_text(encoding="utf-8")
        self.assertIn("plain_error(row.last_error)", text)       # the Test button's toast
        self.assertIn("plain_error(params.get(\"connect_error\"))", text)
        self.assertIn('frappe.set_route("conversation-inboxes")', text)
        self.assertIn("sch-open-chat-channels", text)


if __name__ == "__main__":
    unittest.main()
