"""Media Studio and Drive connection pages: static checks (no bench, no browser)."""
import csv
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
JS = {
    "media_studio": PAGES / "media_studio" / "media_studio.js",
    "drive_connection": PAGES / "drive_connection" / "drive_connection.js",
    "helper": APP / "public" / "js" / "rsa_media.js",
    "brand": APP / "public" / "js" / "rsa_brand.js",
    "publish": APP / "public" / "js" / "rsa_publish.js",
    "autopilot": APP / "public" / "js" / "rsa_autopilot.js",
    "inbox": PAGES / "approval_inbox" / "approval_inbox.js",
}
API = (APP / "api_v1_media.py").read_text(encoding="utf-8")
DRIVE_API = (APP / "api_v1_drive.py").read_text(encoding="utf-8")


def whitelisted(source):
    return set(re.findall(r"@frappe\.whitelist\([^)]*\)\n(?:@[^\n]+\n)*def (\w+)\(", source))


class PageFileTests(unittest.TestCase):
    def test_each_page_has_valid_json_python_package_and_script(self):
        for folder, name, title in (("media_studio", "media-studio", "Media Studio"),
                                    ("drive_connection", "drive-connection", "Google Drive")):
            data = json.loads((PAGES / folder / f"{folder}.json").read_text(encoding="utf-8"))
            self.assertEqual((data["doctype"], data["name"], data["page_name"], data["title"]), ("Page", name, name, title))
            self.assertEqual(data["module"], "Reckon Sales Agent")
            roles = {r["role"] for r in data["roles"]}
            self.assertIn("Reckon Sales Agent User", roles)
            self.assertTrue((PAGES / folder / "__init__.py").exists())
            self.assertTrue((PAGES / folder / f"{folder}.css").exists())
            self.assertIn(f'frappe.pages["{name}"].on_page_load', JS[folder].read_text(encoding="utf-8"))

    def test_javascript_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for key, path in JS.items():
            done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, f"{key}: {done.stderr}")


class PageSafetyTests(unittest.TestCase):
    def text(self, key):
        return JS[key].read_text(encoding="utf-8")

    def test_no_company_or_tenant_is_sent_from_the_browser(self):
        for key in JS:
            self.assertIsNone(re.search(r"company|tenant", self.text(key), re.I), key)

    def test_the_pages_call_only_endpoints_that_exist(self):
        media = whitelisted(API)
        calls = set(re.findall(r'call\("(\w+)"', self.text("media_studio") + self.text("helper") + self.text("brand")))
        calls |= set(re.findall(r'API \+ "(\w+)"', self.text("helper")))
        self.assertTrue(calls)
        self.assertEqual(calls - media, set())
        drive = whitelisted(DRIVE_API)
        drive_calls = set(re.findall(r'API \+ "(\w+)"', self.text("drive_connection")))
        self.assertEqual(drive_calls, {"connection_status", "get_picker_config", "start_oauth", "select_root_folder", "disconnect"})
        self.assertEqual(drive_calls - drive, set())
        self.assertIn("reckon_sales_agent.api_v1_drive.connection_status", self.text("media_studio"))

    def test_no_secrets_tokens_or_inline_keys(self):
        for key in JS:
            text = self.text(key)
            self.assertIsNone(re.search(r"(sk-[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_-]{10,}|Bearer\s|access_token|refresh_token|client_secret|api[_-]?key)", text, re.I), key)
            self.assertNotIn("googleapis.com", text)
            self.assertNotIn("drive_file_id", text)

    def test_pictures_load_only_through_the_servers_file_endpoint_and_names_are_escaped(self):
        helper = self.text("helper")
        self.assertIn('"asset_file"', helper)
        self.assertNotRegex(helper, r"src=\"\$\{(?!e\()")

    def test_only_https_google_addresses_are_followed_and_the_connect_flag_is_handled(self):
        text = self.text("drive_connection")
        self.assertIn("https:", text)
        self.assertIn("drive_error", text)
        self.assertIn('"drive"', text)
        self.assertIn("rsa_picker", text)
        self.assertIn("select_root_folder", text)

    def test_the_form_asks_before_spending_and_shows_the_estimate(self):
        text = self.text("media_studio")
        self.assertIn('"estimate_cost"', text)
        self.assertIn("frappe.confirm", text)
        self.assertIn("idempotency_key", text)

    def test_the_approval_dialog_asks_for_a_reason_on_rejection(self):
        self.assertIn("reqd: approving ? 0 : 1", self.text("helper"))


class PlainLanguageTests(unittest.TestCase):
    BANNED = re.compile(r"\b(job id|trace|payload|endpoint|OAuth|token|API|JSON|idempotenc|tenant|aspect ratio|provider|Frappe|LLM|prompt)\b", re.I)

    def strings(self):
        found = []
        for path in JS.values():
            found += re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8"))
        return found

    def test_visible_text_has_no_jargon_or_codes(self):
        strings = self.strings()
        self.assertGreater(len(strings), 60)
        for s in strings:
            self.assertIsNone(self.BANNED.search(s), s)
            self.assertNotRegex(s, r"\b[A-Z_]{4,}\b", s)

    def test_every_label_has_a_bangla_translation(self):
        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            have = {r[0] for r in csv.reader(fh)}
        with open(APP / "translations" / "sa_r2_bn.csv", encoding="utf-8", newline="") as fh:  # round 2 rows, until the lead merges them into bn.csv
            have |= {r[0] for r in csv.reader(fh)}
        missing = [s for s in self.strings() if s not in have]
        self.assertEqual(missing, [])

    def test_the_server_messages_are_plain(self):
        for text in re.findall(r'_\("((?:[^"\\]|\\.)*)"\)', API):
            self.assertIsNone(self.BANNED.search(text), text)
            self.assertNotRegex(text, r"(?<![,\d])\b\d{3}\b(?!,)")


if __name__ == "__main__":
    unittest.main()
