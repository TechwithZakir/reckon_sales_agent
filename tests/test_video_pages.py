"""Video Studio page: static checks (no bench, no browser)."""
import csv
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGE = APP / "reckon_sales_agent" / "page" / "video_studio"
JS = {"page": PAGE / "video_studio.js", "helper": APP / "public" / "js" / "rsa_video.js"}
VIDEO_API = (APP / "api_v1_video.py").read_text(encoding="utf-8")
MEDIA_API = (APP / "api_v1_media.py").read_text(encoding="utf-8")


def whitelisted(source):
    """name -> method for every whitelisted function."""
    found = re.findall(r'@frappe\.whitelist\(methods=\["(\w+)"\]\)\n(?:@[^\n]+\n)*def (\w+)\(', source)
    return {name: method for method, name in found}


def text(key):
    return JS[key].read_text(encoding="utf-8")


class PageFileTests(unittest.TestCase):
    def test_page_json_package_and_script(self):
        data = json.loads((PAGE / "video_studio.json").read_text(encoding="utf-8"))
        self.assertEqual((data["doctype"], data["name"], data["page_name"], data["title"]),
                         ("Page", "video-studio", "video-studio", "Video Studio"))
        self.assertEqual(data["module"], "Reckon Sales Agent")
        self.assertIn("Reckon Sales Agent User", {r["role"] for r in data["roles"]})
        self.assertTrue((PAGE / "__init__.py").exists())
        self.assertTrue((PAGE / "video_studio.css").exists())
        self.assertIn('frappe.pages["video-studio"].on_page_load', text("page"))

    def test_javascript_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for key, path in JS.items():
            done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, f"{key}: {done.stderr}")

    def test_the_page_shares_the_media_helpers_instead_of_copying_them(self):
        self.assertIn("rsa_media.js", text("page"))
        self.assertIn("window.rsa_media", text("helper"))
        self.assertNotIn("escape_html", text("helper"))


class EndpointUseTests(unittest.TestCase):
    def test_every_call_uses_an_existing_endpoint_with_the_right_method(self):
        video, media = whitelisted(VIDEO_API), whitelisted(MEDIA_API)
        self.assertTrue(video)
        body = text("page") + text("helper")
        calls = []
        for m in re.finditer(r'V[(][)][.]call[(]"(\w+)"', body):
            rest = body[m.end():m.end() + 160].split(";")[0].split(chr(10))[0]
            calls.append((m.group(1), "POST" if '"POST"' in rest else "GET"))
        self.assertGreater(len(calls), 5)
        for name, method in calls:
            self.assertIn(name, video, name)
            self.assertEqual(method, video[name], name)
        self.assertEqual({n for n, _m in calls} - set(video), set())
        # Approving a finished video reuses the media endpoint (POST), not a copy.
        self.assertRegex(text("helper"), r'M\.call\("decide_approval",[^;]*"POST"\)')
        self.assertEqual(media["decide_approval"], "POST")
        self.assertNotIn("decide_approval", video)

    def test_reads_are_get_and_writes_are_post_in_the_python_api(self):
        v = whitelisted(VIDEO_API)
        for name in ("get_storyboard", "get_job", "list_videos", "video_file"):
            self.assertEqual(v[name], "GET")
        for name in ("create_storyboard", "approve_storyboard", "cancel_job", "retry_scene"):
            self.assertEqual(v[name], "POST")

    def test_the_helper_defaults_to_get_like_media_and_the_video_file_path_is_the_server_endpoint(self):
        self.assertIn('type || "GET"', text("helper"))
        self.assertIn('"video_file"', text("helper"))

    def test_the_cost_and_total_are_shown_and_confirmed_before_approving(self):
        page = text("page")
        self.assertIn("Total length", page)
        self.assertIn("Expected cost", page)
        self.assertIn("frappe.confirm", page)
        self.assertLess(page.index("frappe.confirm"), page.index('"approve_storyboard"'))

    def test_failed_scenes_can_be_retried_one_at_a_time(self):
        self.assertIn("data-retry", text("page"))
        self.assertIn("scene_no", text("page"))

    def test_the_rejection_dialog_asks_for_a_reason(self):
        self.assertIn("reqd: approving ? 0 : 1", text("helper"))


class SafetyTests(unittest.TestCase):
    def test_no_company_or_tenant_is_sent_from_the_browser(self):
        for key in JS:
            self.assertIsNone(re.search(r"company|tenant", text(key), re.I), key)

    def test_no_secrets_keys_or_drive_ids(self):
        for key in JS:
            t = text(key)
            self.assertIsNone(re.search(r"(sk-[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_-]{10,}|Bearer\s|access_token|refresh_token|client_secret|api[_-]?key)", t, re.I), key)
            self.assertNotIn("googleapis.com", t)
            self.assertNotIn("drive_file_id", t)

    def test_videos_load_only_through_the_server_and_values_are_escaped(self):
        helper = text("helper")
        self.assertNotRegex(helper, r"src=\"\$\{(?!e\()")
        self.assertNotRegex(text("page") + helper, r"[$][{]\s*\w+[.](?:brief|filename|visual_prompt|narration)(?![\w])")

    def test_keyboard_and_screen_reader_support(self):
        self.assertIn("aria-label", text("helper"))
        self.assertIn("aria-label", text("page"))
        self.assertIn('role="tab"', text("page"))
        self.assertIn("focus-visible", (PAGE / "video_studio.css").read_text(encoding="utf-8"))
        self.assertIn("@media (max-width: 600px)", (PAGE / "video_studio.css").read_text(encoding="utf-8"))
        self.assertIn("controls", text("helper"))

    def test_no_money_is_spent_or_anything_posted_without_saying_so(self):
        page = text("page")
        self.assertIn("Nothing is paid for until you approve the plan", page)
        self.assertIn("nothing is posted anywhere without your approval", page)


class PlainLanguageTests(unittest.TestCase):
    BANNED = re.compile(r"\b(job id|trace|payload|endpoint|OAuth|token|API|JSON|idempotenc|tenant|aspect ratio|provider|Frappe|LLM|prompt|storyboard|FFmpeg|codec|TTS|STT)\b", re.I)

    def strings(self):
        found = []
        for path in JS.values():
            found += re.findall(r'__\(\s*"([^"]*)"', path.read_text(encoding="utf-8"))
        return found

    def test_visible_text_has_no_jargon_or_codes(self):
        strings = self.strings()
        self.assertGreater(len(strings), 50)
        for s in strings:
            self.assertIsNone(self.BANNED.search(s), s)
            self.assertNotRegex(s, r"\b[A-Z_]{4,}\b", s)

    def test_every_label_has_a_bangla_translation(self):
        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            have = {r[0]: r[1] for r in csv.reader(fh) if len(r) > 1}
        with open(APP / "translations" / "sa_r2_bn.csv", encoding="utf-8", newline="") as fh:  # round 2 rows, until the lead merges them into bn.csv
            have.update({r[0]: r[1] for r in csv.reader(fh) if len(r) > 1})
        missing = [s for s in self.strings() if not have.get(s)]
        self.assertEqual(missing, [])

    def test_the_server_messages_are_plain_and_translated(self):
        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            have = {r[0] for r in csv.reader(fh)}
        for t in re.findall(r'_\("([^"]*)"\)', VIDEO_API):
            self.assertIsNone(self.BANNED.search(t), t)
            self.assertIn(t, have, t)


if __name__ == "__main__":
    unittest.main()
