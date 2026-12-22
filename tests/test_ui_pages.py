"""Static checks for every Media/Video/Drive/Canva/Inbox screen: right HTTP method per call, cache-busting, plain words,
Bangla, phone width and keyboard focus. No bench, no browser."""
import csv
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
JSDIR = APP / "public" / "js"
PAGE_JS = {
    "media_studio": PAGES / "media_studio" / "media_studio.js",
    "video_studio": PAGES / "video_studio" / "video_studio.js",
    "drive_connection": PAGES / "drive_connection" / "drive_connection.js",
    "approval_inbox": PAGES / "approval_inbox" / "approval_inbox.js",
}
HELPERS = {n: JSDIR / f"{n}.js" for n in ("rsa_media", "rsa_video", "rsa_publish", "rsa_brand", "rsa_picker", "rsa_canva", "rsa_run_log")}
ALL_JS = {**PAGE_JS, **HELPERS}
# Every API module a screen may call, by the dotted name the JS uses.
API_FILES = {f"reckon_sales_agent.{p.stem}.": p for p in APP.glob("api_v1_*.py")}
SCREEN_STRINGS = [p for k, p in ALL_JS.items() if k != "rsa_canva"]  # rsa_canva has its own tests


def text(path):
    return path.read_text(encoding="utf-8")


def whitelist_methods(source):
    """name -> set of allowed HTTP methods (all when the decorator does not restrict)."""
    out = {}
    for m in re.finditer(r"@frappe\.whitelist\(([^)]*)\)\n(?:@[^\n]+\n)*def (\w+)\(", source):
        found = re.search(r"methods=\[([^\]]*)\]", m.group(1))
        out[m.group(2)] = {x.strip(" \"'") for x in found.group(1).split(",")} if found else {"GET", "POST", "PUT", "DELETE"}
    return out


def balanced(src, start):
    """The text of a call from its opening bracket to the matching close."""
    depth, i = 0, start
    while i < len(src):
        c = src[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
        i += 1
    return src[start:]


def calls_in(path):
    """(api module prefix, method name, HTTP method) for each server call the file makes."""
    src = text(path)
    api = re.search(r'const API = "(reckon_sales_agent\.api_v1_\w+\.)"', src)
    prefix = api.group(1) if api else None
    found = []
    # helper style: call("name", {...}, "POST") / M().call(...) / V().call(...) / P()... through the file's own API prefix
    for m in re.finditer(r'(?<![\w.])(?:[A-Z]\(\)\.)?call\(\s*"(\w+)"', src):
        body = balanced(src, src.index("call(", m.start()) + 4)
        who = prefix
        if src[m.start():m.start() + 3] == "M()":
            who = "reckon_sales_agent.api_v1_media."
        if src[m.start():m.start() + 3] == "V()":
            who = "reckon_sales_agent.api_v1_video."
        found.append((who, m.group(1), "POST" if '"POST"' in body else "GET"))
    # frappe.call({ method: API + "x", type: "GET" })
    for m in re.finditer(r"frappe\.call\(\{", src):
        body = balanced(src, m.end() - 1)
        meth = re.search(r'method:\s*(?:API \+ )?"([\w.]+)"', body)
        kind = re.search(r'type:\s*"(\w+)"', body)
        if meth:
            name = meth.group(1)
            who, _, short = name.rpartition(".")
            found.append((who + "." if who else prefix, short, kind.group(1) if kind else "POST"))
    for m in re.finditer(r'frappe\.xcall\(\s*(?:API \+ )?"([\w.]+)"', src):
        name = m.group(1)
        who, _, short = name.rpartition(".")
        found.append((who + "." if who else prefix, short, "POST"))  # xcall always posts
    return found


class MethodMatchTests(unittest.TestCase):
    def test_every_call_reaches_an_existing_endpoint_with_the_right_method(self):
        total = 0
        for key, path in ALL_JS.items():
            for who, name, http in calls_in(path):
                self.assertIn(who, API_FILES, f"{key}: {name}")
                methods = whitelist_methods(text(API_FILES[who]))
                self.assertIn(name, methods, f"{key} calls {who}{name}, which does not exist")
                self.assertIn(http, methods[name], f"{key} calls {name} with {http} but it allows {sorted(methods[name])}")
                total += 1
        self.assertGreater(total, 45)

    def test_get_only_endpoints_are_never_called_with_xcall(self):
        for key, path in ALL_JS.items():
            src = text(path)
            for m in re.finditer(r'frappe\.xcall\(\s*(?:API \+ )?"([\w.]+)"', src):
                short = m.group(1).rpartition(".")[2]
                for who, api_file in API_FILES.items():
                    methods = whitelist_methods(text(api_file))
                    if short in methods and who.rstrip(".") in (re.search(r'const API = "([\w.]+?)\."', src) or [None, ""])[1]:
                        self.assertIn("POST", methods[short], f"{key}: xcall posts, {short} is GET only")


class FileTests(unittest.TestCase):
    def test_javascript_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for key, path in ALL_JS.items():
            done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, f"{key}: {done.stderr}")

    def test_every_script_and_style_a_page_loads_is_versioned_so_browsers_do_not_keep_old_copies(self):
        for key, path in PAGE_JS.items():
            src = text(path)
            requires = re.findall(r"frappe\.require\(\[(.*?)\]", src, re.S)
            self.assertTrue(requires, key)
            for block in requires:
                for item in re.split(r",\s*(?=[\"'A-Za-z])", block.strip()):
                    self.assertRegex(item, r"\+ (V|v)\b", f"{key}: {item}")
            self.assertRegex(src, r'(const|let) (V|v) = "\?v=\d{8}[a-z]?"', key)
            for url in re.findall(r'"(/assets/reckon_sales_agent/[^"]+)"', src):
                rel = url.replace("/assets/reckon_sales_agent/", "")
                self.assertTrue((APP / "public" / rel).exists(), f"{key} loads {url}, which does not exist")

    def test_the_version_numbers_agree_and_the_page_records_were_bumped(self):
        versions = {re.search(r'"\?v=(\w+)"', text(p)).group(1) for p in PAGE_JS.values()}
        self.assertEqual(len(versions), 1, versions)
        for folder in ("media_studio", "video_studio", "drive_connection", "approval_inbox"):
            data = json.loads(text(PAGES / folder / f"{folder}.json"))
            self.assertGreaterEqual(data["modified"], "2026-12-13", folder)
            self.assertTrue((PAGES / folder / "__init__.py").exists())
            self.assertIn("Reckon Sales Agent Manager", {r["role"] for r in data["roles"]})

    def test_the_inbox_page_is_for_managers_only(self):
        roles = {r["role"] for r in json.loads(text(PAGES / "approval_inbox" / "approval_inbox.json"))["roles"]}
        self.assertNotIn("Reckon Sales Agent User", roles)
        self.assertIn("approval-inbox", text(PAGES / "approval_inbox" / "approval_inbox.json"))

    def test_phone_width_and_keyboard_focus_are_styled(self):
        css = text(APP / "public" / "css" / "rsa_media.css")
        self.assertIn("focus-visible", css)
        self.assertIn("@media (max-width: 600px)", css)
        self.assertIn(".rsa-inbox-item", css)
        self.assertIn(".rsa-brand-field", css)


class InboxScreenTests(unittest.TestCase):
    src = text(PAGE_JS["approval_inbox"])

    def test_the_four_states_are_there(self):
        for needle in ('"loading"', '"error"', '"denied"', "Nothing is waiting for you", 'role="alert"', 'role="status"'):
            self.assertIn(needle, self.src)

    def test_it_is_keyboard_and_screen_reader_friendly(self):
        for needle in ('tabindex="-1"', 'aria-live="polite"', "aria-label"):
            self.assertIn(needle, self.src)

    def test_every_decision_goes_through_the_owners_endpoints(self):
        for name in ("decide_run", "decide_publication"):
            self.assertIn(f'call("{name}"', self.src)
        self.assertIn("rsa_video.decide", self.src)
        self.assertIn("M().decide", self.src)
        self.assertNotIn("fingerprint", self.src)                      # the safety fingerprint stays on the server

    def test_rejecting_needs_a_reason_and_nothing_is_decided_without_a_click(self):
        self.assertIn("reqd: approve ? 0 : 1", self.src)
        self.assertNotRegex(self.src, r"setInterval|auto_?approve")

    def test_missing_sections_are_explained_not_hidden(self):
        self.assertIn("Not shown yet", self.src)


class PostingScreenTests(unittest.TestCase):
    src = text(HELPERS["rsa_publish"])

    def test_the_rules_are_explained_in_plain_words_and_the_manager_path_differs(self):
        for needle in ("Only an approved picture can be posted.", "A manager has to approve the post first",
                       "You are a manager, so your choice here approves the post", "You can cancel a post at any time"):
            self.assertIn(needle, self.src)

    def test_the_schedule_picker_is_for_managers_and_defaults_to_the_safe_path(self):
        self.assertIn('fieldtype: "Datetime"', self.src)
        self.assertIn("manager ? [", self.src)
        self.assertIn("Send for approval", self.src)

    def test_only_three_channels_are_offered(self):
        self.assertIn('["Facebook Page", "LinkedIn", "Instagram"]', self.src)


class VideoScreenTests(unittest.TestCase):
    src = text(PAGE_JS["video_studio"])

    def test_only_the_four_designed_lengths_are_offered(self):
        self.assertIn("const LENGTHS = [10, 15, 20, 30];", self.src)

    def test_voice_language_overlay_logo_and_platform_choices_exist(self):
        for needle in ('data-f="voice"', 'data-f="language"', 'data-f="overlay_text"', 'data-f="logo_position"', 'data-f="platform"', 'data-f="lexicon"'):
            self.assertIn(needle, self.src)

    def test_other_sizes_are_a_new_version_that_waits_for_approval(self):
        self.assertIn("make_platform_version", self.src)
        self.assertIn("wait for your approval", self.src)


class DrivePageTests(unittest.TestCase):
    src = text(PAGE_JS["drive_connection"])

    def test_the_folder_chooser_is_offered_only_when_the_server_says_it_is_set_up(self):
        self.assertIn("this.picker.enabled", self.src)
        self.assertIn("Use a new Reckon Sales Agent folder", self.src)
        self.assertIn("get_picker_config", self.src)

    def test_status_reconnect_and_revoke_are_there(self):
        for needle in ("Reconnect Google Drive", "Disconnect and remove access", 'data-act="disconnect"', "s.account"):
            self.assertIn(needle, self.src)

    def test_the_picked_folder_is_sent_to_the_server_which_checks_it(self):
        self.assertIn('select_root_folder", { folder_id: folder }', self.src)


class PickerScriptTests(unittest.TestCase):
    src = text(HELPERS["rsa_picker"])

    def test_it_asks_only_for_the_per_file_scope_and_keeps_the_grant_in_the_browser(self):
        self.assertIn("drive.file", self.src)
        self.assertNotIn("auth/drive\"", self.src)
        self.assertNotIn("drive.readonly", self.src)
        self.assertNotRegex(self.src, r"frappe\.(x?call|ajax)|localStorage|sessionStorage|fetch\(|XMLHttpRequest")

    def test_it_holds_no_secret_and_loads_only_googles_own_scripts(self):
        self.assertIsNone(re.search(r"(client_secret|refresh_token|AIza[0-9A-Za-z_-]{10,}|sk-[A-Za-z0-9]{10,})", self.src))
        urls = re.findall(r'"(https://[^"]+)"', self.src)
        for url in urls:
            self.assertRegex(url, r"^https://(apis\.google\.com|accounts\.google\.com|www\.googleapis\.com)/")


class WordsTests(unittest.TestCase):
    BANNED = re.compile(r"\b(job id|trace|payload|endpoint|OAuth|token|API|JSON|idempotenc|tenant|aspect ratio|provider|Frappe|LLM|prompt|storyboard|FFmpeg|codec|TTS|STT|webhook|fingerprint)\b", re.I)

    def strings(self):
        found = []
        for path in SCREEN_STRINGS:
            found += re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"', text(path))
        return found

    def test_visible_text_has_no_jargon_or_codes(self):
        strings = self.strings()
        self.assertGreater(len(strings), 250)
        for s in strings:
            self.assertIsNone(self.BANNED.search(s), s)
            self.assertNotRegex(s, r"\b[A-Z_]{4,}\b", s)

    def test_no_screen_sends_a_company_or_shows_a_drive_id(self):
        for key, path in ALL_JS.items():
            if key == "rsa_canva":
                continue
            src = text(path)
            self.assertIsNone(re.search(r"company|tenant", src, re.I), key)
            self.assertNotIn("drive_file_id", src, key)

    def test_every_label_has_a_bangla_translation(self):
        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            have = {r[0]: r[1] for r in csv.reader(fh) if len(r) > 1}
        with open(APP / "translations" / "sa_r2_bn.csv", encoding="utf-8", newline="") as fh:  # round 2 rows, until the lead merges them into bn.csv
            have.update({r[0]: r[1] for r in csv.reader(fh) if len(r) > 1})
        missing = [s for s in self.strings() if not have.get(s)]
        self.assertEqual(missing, [])

    def test_the_server_messages_of_the_new_apis_are_translated_and_plain(self):
        with open(APP / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            have = {r[0] for r in csv.reader(fh)}
        for name in ("api_v1_inbox", "api_v1_media", "api_v1_video"):
            for t in re.findall(r'(?<![\w.])_\("((?:[^"\\]|\\.)*)"\)', text(APP / f"{name}.py")):
                self.assertIn(t, have, f"{name}: {t}")
                self.assertIsNone(re.search(r"\b(API|OAuth|token|payload|JSON)\b", t), t)


class GalleryTests(unittest.TestCase):
    def test_a_video_is_never_drawn_as_a_picture_and_guides_are_pictures_only(self):
        media = text(JSDIR / "rsa_media.js")
        self.assertIn("<video preload=\"metadata\" muted", media)
        self.assertIn("isVideo(a)", media)
        studio = text(PAGES / "media_studio" / "media_studio.js")
        self.assertIn("M().isImage(a)", studio)

    def test_versions_control_and_canva_names(self):
        media = text(JSDIR / "rsa_media.js")
        self.assertIn("data-versions", media)
        self.assertIn("get_versions", media)
        canva = text(JSDIR / "rsa_canva.js")
        self.assertIn("Brought back as version {0}", canva)
        self.assertNotIn('__("Picture {0}"', canva)


class RunsAndUsagePageTests(unittest.TestCase):
    """The Agent Runs and Costs and Usage screens: purpose-built pages on the shared rsa_ui set."""

    PAGES_NEW = {"agent_runs": "agent-runs", "usage_overview": "usage-overview"}

    def test_pages_exist_with_roles_and_the_shared_set(self):
        for folder, route in self.PAGES_NEW.items():
            js = text(PAGES / folder / f"{folder}.js")
            self.assertIn(f'frappe.pages["{route}"]', js)
            self.assertIn("js/rsa_ui.js", js)
            self.assertIn("css/rsa_ui.css", js)
            self.assertIn("?v=", js)
            self.assertIn("data-focus", js)  # focus goes to the heading
            meta = json.loads(text(PAGES / folder / f"{folder}.json"))
            self.assertEqual(meta["page_name"], route)
            roles = {r["role"] for r in meta["roles"]}
            self.assertIn("System Manager", roles)
        usage = json.loads(text(PAGES / "usage_overview" / "usage_overview.json"))
        self.assertNotIn("Reckon Sales Agent User", {r["role"] for r in usage["roles"]})

    def test_calls_go_to_real_whitelisted_functions_with_the_right_method(self):
        agents = text(APP / "api_v1_agents.py")
        runs = text(PAGES / "agent_runs" / "agent_runs.js")
        for name in ("list_executions", "get_execution", "cancel_execution", "retry_execution"):
            self.assertIn(f"def {name}(", agents)
            self.assertIn(f'"{name}"', runs.replace("API + ", ""))
        self.assertRegex(runs, r'cancel_execution",[^)]*"POST"')
        self.assertRegex(runs, r'retry_execution",[^)]*"POST"')
        self.assertIn("get_usage_overview", text(PAGES / "usage_overview" / "usage_overview.js"))
        self.assertEqual(whitelist_methods(text(APP / "api_v1_media.py")).get("get_usage_overview"), {"GET"})

    def test_stop_and_retry_ask_first_and_no_company_is_sent(self):
        runs = text(PAGES / "agent_runs" / "agent_runs.js")
        self.assertEqual(runs.count("U().confirm("), 2)
        for path in (runs, text(PAGES / "usage_overview" / "usage_overview.js"), text(JSDIR / "rsa_ui.js")):
            self.assertNotRegex(path, r"(?i)company|tenant")


if __name__ == "__main__":
    unittest.main()
