"""Canva UI: static checks (no bench, no browser). JSON, syntax, whitelist/method matching, safety, plain words, Bangla."""
import csv
import json
import re
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
CANVA_JS = APP / "public" / "js" / "rsa_canva.js"
CANVA_CSS = APP / "public" / "css" / "rsa_canva.css"
STUDIO_JS = PAGES / "media_studio" / "media_studio.js"
DRIVE_JS = PAGES / "drive_connection" / "drive_connection.js"
ALL_JS = {"canva": CANVA_JS, "media_studio": STUDIO_JS, "drive_connection": DRIVE_JS}
API = (APP / "api_v1_canva.py").read_text(encoding="utf-8")
MEDIA_API = (APP / "api_v1_media.py").read_text(encoding="utf-8")


def whitelisted(source):
    """name -> methods for each whitelisted function."""
    return {m.group(2): re.findall(r'"(GET|POST)"', m.group(1))
            for m in re.finditer(r"@frappe\.whitelist\(([^)]*)\)\n(?:@[^\n]+\n)*def (\w+)\(", source)}


def text(path):
    return path.read_text(encoding="utf-8")


class FileTests(unittest.TestCase):
    def test_page_json_files_stay_valid(self):
        for folder in ("media_studio", "drive_connection"):
            json.loads((PAGES / folder / f"{folder}.json").read_text(encoding="utf-8"))

    def test_javascript_parses(self):
        import shutil as sh

        node = sh.which("node")
        if not node:
            self.skipTest("node is not installed")
        for key, path in ALL_JS.items():
            done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, f"{key}: {done.stderr}")

    def test_the_css_exists_and_is_scoped_to_canva_classes(self):
        css = text(CANVA_CSS)
        selectors = re.findall(r"([^{}]+)\{", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
        for sel in selectors:
            if sel.strip().startswith("@media"):
                continue
            for part in sel.split(","):
                self.assertIn("rsa-canva", part, part)
        self.assertIn("focus-visible", css)
        self.assertIn("max-width: 600px", css)

    def test_the_mounts_are_small_marked_and_load_the_new_files(self):
        studio, drive = text(STUDIO_JS), text(DRIVE_JS)
        self.assertEqual(studio.count("RSA-805"), 3)
        self.assertEqual(drive.count("RSA-805"), 2)
        for src in (studio, drive):
            self.assertIn("/assets/reckon_sales_agent/js/rsa_canva.js", src)
            self.assertIn("/assets/reckon_sales_agent/css/rsa_canva.css", src)
        self.assertIn("mountPictures", studio)
        self.assertIn("mountCard", drive)


class WhitelistMatchTests(unittest.TestCase):
    def test_every_endpoint_the_page_calls_exists_and_is_called_with_its_own_method(self):
        api = whitelisted(API)
        src = text(CANVA_JS)
        calls = []
        for m in re.finditer(r'\b(?:call|quiet)\("(\w+)"', src):
            depth, i = 1, m.end()
            while depth and i < len(src):
                depth += {"(": 1, ")": -1}.get(src[i], 0)
                i += 1
            calls.append((m.group(1), "POST" if '"POST"' in src[m.end():i] else None))
        self.assertTrue(calls)
        used = {}
        for name, method in calls:
            self.assertIn(name, api, name)
            used[name] = method or "GET"
        for name, method in used.items():
            self.assertEqual(api[name], [method], f"{name}: page uses {method}, endpoint allows {api[name]}")
        self.assertEqual(set(used), {"connection_status", "start_oauth", "disconnect", "edit_in_canva", "get_edit_link",
                                     "bring_back", "list_designs"})

    def test_the_callback_is_get_only_and_the_page_never_calls_it(self):
        self.assertEqual(whitelisted(API)["oauth_callback"], ["GET"])
        self.assertNotIn("oauth_callback", text(CANVA_JS))

    def test_the_page_never_uses_xcall_which_would_post(self):
        self.assertNotIn("xcall", text(CANVA_JS))

    def test_the_picture_file_endpoint_it_uses_is_a_real_get_endpoint(self):
        self.assertEqual(whitelisted(MEDIA_API)["asset_file"], ["GET"])
        self.assertIn("api_v1_media.asset_file", text(CANVA_JS))

    def test_the_landing_page_and_flags_match_between_server_and_page(self):
        self.assertIn('LANDING = "/desk/media-studio"', API)
        for flag in ("canva=connected", "canva_error"):
            self.assertIn(flag, API)
        src = text(CANVA_JS)
        self.assertIn('params.get("canva")', src)
        self.assertIn('params.get("canva_error")', src)


class SafetyTests(unittest.TestCase):
    def test_no_company_or_tenant_is_sent_from_the_browser(self):
        for key, path in ALL_JS.items():
            body = text(path)
            if key != "canva":  # the two older pages are covered by their own tests; only check what RSA-805 added
                body = "\n".join(line for line in body.splitlines() if "RSA-805" in line or "rsa_canva" in line)
            self.assertIsNone(re.search(r"company|tenant", body, re.I), key)

    def test_no_secrets_or_provider_addresses_in_the_page(self):
        src = text(CANVA_JS)
        self.assertIsNone(re.search(r"(sk-[A-Za-z0-9]{10,}|Bearer\s|access_token|refresh_token|client_secret|api[_-]?key|code_verifier)", src, re.I))
        self.assertNotIn("api.canva.com", src)
        self.assertNotIn("drive_file_id", src)

    def test_the_edit_link_is_never_stored_logged_or_put_in_the_address_bar(self):
        src = text(CANVA_JS)
        self.assertNotRegex(src, r"localStorage|sessionStorage|indexedDB|document\.cookie")
        self.assertNotRegex(src, r"console\.|frappe\.log|\.set_route\([^)]*edit_url")
        self.assertNotRegex(src, r"(local|session)Storage[^;]*edit_url|edit_url[^;]*(local|session)Storage")
        self.assertNotRegex(src, r"window\.open\([^)]*edit_url|location\.href\s*=\s*[^;]*edit_url")
        self.assertNotRegex(src, r"data-[\w-]*url")

    def test_the_link_opens_in_a_new_tab_that_cannot_reach_back_and_only_for_canva(self):
        src = text(CANVA_JS)
        self.assertIn('target="_blank" rel="noopener noreferrer"', src)
        self.assertIn("isCanvaLink", src)
        self.assertIn('u.protocol === "https:"', src)

    def test_everything_shown_is_escaped(self):
        src = text(CANVA_JS)
        for m in re.finditer(r"\$\{([^}]+)\}", src):
            expr = m.group(1).strip()
            if re.match(r"(e\(|explainer\(|manage|body|again|SETTINGS|rows|designRow|connected|s\.|word|DESIGN|labels|FORMATS)", expr):
                continue
            if expr.startswith(("manage ?", "again ?", "rows.", "a.", "s.", "d.", "window.", "$")) or "?" in expr:
                continue
            self.fail(f"possibly unescaped value: {expr}")

    def test_the_server_never_returns_the_stored_address(self):
        design_view = re.search(r"def _design_view.*?return", API, re.S).group(0)
        self.assertNotIn("edit_url", design_view)
        self.assertNotIn("canva_design_id", design_view)


class PlainLanguageTests(unittest.TestCase):
    BANNED = re.compile(r"\b(job id|trace|payload|endpoint|OAuth|token|API|JSON|idempotenc|tenant|provider|Frappe|LLM|prompt|PKCE|scope)\b", re.I)

    def strings(self):
        return re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"', text(CANVA_JS))

    def test_visible_text_has_no_jargon(self):
        strings = self.strings()
        self.assertGreater(len(strings), 40)
        for s in strings:
            self.assertIsNone(self.BANNED.search(s), s)
            self.assertNotRegex(s, r"\b[A-Z_]{4,}\b", s)

    def test_the_four_promises_are_on_screen(self):
        src = " ".join(self.strings())
        for phrase in ("You need a Canva account", "come back only when you choose Bring back from Canva",
                       "The original picture is never replaced. A new version is added for approval",
                       "Nothing is posted without approval"):
            self.assertIn(phrase, src)

    def test_failures_are_explained_in_plain_words(self):
        src = " ".join(self.strings())
        for phrase in ("Canva may not be connected", "premium elements needs a Canva plan", "Canva is busy",
                       "needs to be connected again"):
            self.assertIn(phrase, src)

    def test_every_label_has_a_bangla_translation(self):
        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            have = {r[0] for r in csv.reader(fh)}
        self.assertEqual([s for s in self.strings() if s not in have], [])
        server = re.findall(r'_\("((?:[^"\\]|\\.)*)"\)', API)
        self.assertEqual([s for s in server if s not in have and "{0}" not in s], [])

    def test_the_server_messages_are_plain(self):
        for s in re.findall(r'_\("((?:[^"\\]|\\.)*)"\)', API):
            self.assertIsNone(self.BANNED.search(s), s)

    def test_keyboard_and_screen_reader_support(self):
        src = text(CANVA_JS)
        self.assertGreaterEqual(src.count("aria-label"), 4)
        for button in re.findall(r'<button[^>]*data-canva-(?:edit|open|back)[^>]*>', src, re.S):
            self.assertIn("aria-label", button)
        self.assertNotIn("tabindex=\"-1\"", src)
        self.assertIn("role=\"region\"", src)


if __name__ == "__main__":
    unittest.main()
