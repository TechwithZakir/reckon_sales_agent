"""Static checks of the website widget's front end and pages (CA3): safe text handling, no tokens in URLs or cookies,
postMessage origin checks, the frame header, and valid JS."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
JS = [ROOT / "public/js/rsa_widget.js", ROOT / "public/js/rsa_widget_frame.js", ROOT / "public/js/rsa_rate.js",
      ROOT / "reckon_sales_agent/page/conversation_inboxes/conversation_inboxes.js"]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class WidgetFrontEnd(unittest.TestCase):
    def test_javascript_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for path in JS:
            result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{path.name}: {result.stderr}")

    def test_no_html_injection_or_cookies_in_visitor_code(self):
        for path in JS[:3]:
            code = read(path)
            self.assertNotIn("innerHTML", code, path.name)
            self.assertNotIn("document.write", code, path.name)
            self.assertNotIn("eval(", code, path.name)
            self.assertNotIn("document.cookie", code, path.name)
            self.assertNotIn("?token=", code, path.name)

    def test_desk_page_never_builds_html_from_server_text(self):
        code = read(JS[3])
        self.assertNotIn("innerHTML", code)
        for line in code.splitlines():
            if "msgprint" in line and "message:" in line:
                self.assertIn("escape_html", line)

    def test_token_travels_in_the_body_only(self):
        code = read(ROOT / "public/js/rsa_widget_frame.js")
        self.assertIn("text/plain", code)
        self.assertIn('credentials: "omit"', code)
        self.assertIn('referrerPolicy: "no-referrer"', code)
        self.assertNotRegex(code, r"API \+ [^;]*token")  # never appended to an address

    def test_loader_checks_message_origin_and_source(self):
        code = read(ROOT / "public/js/rsa_widget.js")
        self.assertIn("event.origin !== site", code)
        self.assertIn("event.source !== frame.contentWindow", code)
        self.assertIn("sandbox", code)
        self.assertRegex(code, r"A-Za-z0-9\]\{24\}")

    def test_frame_only_accepts_messages_from_its_parent(self):
        self.assertIn("event.source !== window.parent", read(ROOT / "public/js/rsa_widget_frame.js"))

    def test_links_from_visitors_are_hardened(self):
        code = read(ROOT / "public/js/rsa_widget_frame.js")
        self.assertIn("noopener noreferrer nofollow ugc", code)
        self.assertIn("https?:", code)

    def test_rate_page_removes_the_token_from_the_address(self):
        self.assertIn("replaceState", read(ROOT / "public/js/rsa_rate.js"))

    def test_rate_and_frame_pages_have_the_privacy_headers(self):
        for name in ("www/chat/frame.py", "www/chat/index.py", "www/rate/index.py"):
            code = read(ROOT / name)
            self.assertIn("Referrer-Policy", code, name)
            self.assertIn("no-store", code, name)
        self.assertIn("frame-ancestors", read(ROOT / "www/chat/frame.py"))
        self.assertIn("X-Frame-Options", read(ROOT / "www/chat/index.py"))

    def test_pages_load_only_our_own_assets(self):
        for name in ("www/chat/frame.html", "www/chat/index.html", "www/rate/index.html"):
            html = read(ROOT / name)
            for src in re.findall(r'(?:src|href)="([^"]+)"', html):
                self.assertTrue(src.startswith("/assets/reckon_sales_agent/"), f"{name}: {src}")

    def test_hooks_route_the_pages(self):
        hooks = read(ROOT / "hooks.py")
        for route in ('"/chat/<public_key>/frame"', '"/chat/<public_key>"', '"/rate/<token>"'):
            self.assertIn(route, hooks)

    def test_frame_security_headers_from_the_allowlist(self):
        source = read(ROOT / "www/chat/frame.py")
        self.assertIn("sessions.frame_ancestors", source)
        from reckon_sales_agent.conversations.widget import session as sessions

        self.assertEqual(sessions.frame_ancestors(""), "'none'")
        self.assertEqual(sessions.frame_ancestors("https://shop.example.com"), "https://shop.example.com")

    def test_bangla_file_is_well_formed(self):
        import csv

        with open(ROOT / "translations/bn.csv", encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertGreater(len(rows), 3000)  # CA3 strings were merged into bn.csv by the lead
        self.assertTrue(all(len(r) == 2 and r[0] and r[1] for r in rows))

    def test_json_files_still_parse(self):
        for path in ROOT.glob("reckon_sales_agent/doctype/conv_*/*.json"):
            json.loads(read(path))


if __name__ == "__main__":
    unittest.main()
