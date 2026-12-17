"""Static checks for the six Social Content Agent pages: every server call matches a whitelisted method and verb, cache busting,
plain words, Bangla, phone width, keyboard focus, no raw HTML sinks. No bench, no browser."""
import csv
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
JSDIR = APP / "public" / "js" / "content"
FOLDERS = {"content_hub": "content-hub", "content_calendar": "content-calendar", "content_studio": "content-studio",
           "content_library": "content-library", "content_ideas": "content-ideas", "content_performance": "content-performance"}
PAGE_JS = {f: PAGES / f / f"{f}.js" for f in FOLDERS}
SHARED = {n: JSDIR / f"{n}.js" for n in ("content_rules", "content_core", "content_cal", "content_views", "content_pics")}
ALL_JS = {**PAGE_JS, **SHARED}
MODULES = {"content": APP / "api_v1_content.py", "ai": APP / "api_v1_content_ai.py"}


def text(path):
    return path.read_text(encoding="utf-8")


def whitelist_methods(source):
    out = {}
    for m in re.finditer(r"@frappe\.whitelist\(([^)]*)\)\n(?:@[^\n]+\n)*def (\w+)\(", source):
        found = re.search(r"methods=\[([^\]]*)\]", m.group(1))
        out[m.group(2)] = {x.strip(" \"'") for x in found.group(1).split(",")} if found else {"GET", "POST", "PUT", "DELETE"}
    return out


def endpoint_table():
    src = text(SHARED["content_core"])
    return {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r'(\w+): \["(content|ai)", "(GET|POST)"\]', src)}


def calls():
    """Every name passed to api(...) in the six pages and the shared files."""
    found = []
    for key, path in ALL_JS.items():
        for m in re.finditer(r'(?:C\(\)\.|rsa_content\.|(?<![\w.]))api\(\s*"(\w+)"', text(path)):
            found.append((key, m.group(1)))
    return found


class CallTests(unittest.TestCase):
    def test_every_call_is_in_the_table_with_a_verb(self):
        table = endpoint_table()
        used = calls()
        self.assertGreater(len(used), 25)
        for key, name in used:
            self.assertIn(name, table, f"{key} calls {name}, which is not in ENDPOINTS")

    def test_no_page_calls_the_server_around_the_table(self):
        for key, path in ALL_JS.items():
            if key == "content_core":
                continue
            self.assertNotRegex(text(path), r"frappe\.(x?call|ajax)\(|fetch\(|XMLHttpRequest", key)

    def test_every_call_matches_a_whitelisted_method_and_verb_once_the_endpoints_exist(self):
        table = endpoint_table()
        for module, path in MODULES.items():
            if not path.exists():
                continue  # the back end for this module has not landed yet; the table is checked against it as soon as it does
            methods = whitelist_methods(text(path))
            for name, (mod, verb) in table.items():
                if mod != module:
                    continue
                self.assertIn(name, methods, f"{path.name} has no whitelisted {name}")
                self.assertIn(verb, methods[name], f"{name}: the page uses {verb}, the endpoint allows {sorted(methods[name])}")

    def test_reads_are_get_and_writes_are_post(self):
        table = endpoint_table()
        for name in ("hub_summary", "list_ideas", "list_items", "get_item", "calendar", "library", "performance", "recommendations", "best_times"):
            self.assertEqual(table[name][1], "GET", name)
        for name, (_, verb) in table.items():
            if name not in ("hub_summary", "list_ideas", "list_items", "get_item", "calendar", "library", "get_media_request", "performance", "recommendations", "best_times"):
                self.assertEqual(verb, "POST", name)

    def test_the_plan_endpoints_are_all_there(self):
        table = endpoint_table()
        for name in ("hub_summary", "list_ideas", "list_items", "get_item", "calendar", "library", "create_item", "update_item", "attach_media",
                     "request_media", "submit_for_approval", "approve_item", "schedule_item", "publish_now", "cancel_item", "reschedule",
                     "duplicate_item", "save_template", "generate_ideas", "generate_variants", "suggest_hashtags", "check_tone", "repurpose",
                     "weekly_plan", "suggest_replies", "performance", "recommendations", "best_times"):
            self.assertIn(name, table)


class FileTests(unittest.TestCase):
    def test_javascript_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for key, path in ALL_JS.items():
            done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, f"{key}: {done.stderr}")

    def test_every_script_and_style_a_page_loads_is_versioned_and_exists(self):
        versions = set()
        for key, path in PAGE_JS.items():
            src = text(path)
            requires = re.findall(r"frappe\.require\(\[(.*?)\]", src, re.S)
            self.assertTrue(requires, key)
            for block in requires:
                for item in re.split(r",\s*(?=B)", block.strip()):
                    self.assertRegex(item, r"\+ V\b", f"{key}: {item}")
            m = re.search(r'const V = "\?v=(\d{8}[a-z]?)"', src)
            self.assertTrue(m, key)
            versions.add(m.group(1))
            for rel in re.findall(r'B \+ "([^"]+)"', src):
                self.assertTrue((APP / "public" / rel).exists(), f"{key} loads {rel}, which does not exist")
        self.assertEqual(len(versions), 1, versions)

    def test_the_page_records_are_complete(self):
        for folder, route in FOLDERS.items():
            data = json.loads(text(PAGES / folder / f"{folder}.json"))
            self.assertEqual(data["page_name"], route)
            self.assertEqual(data["name"], route)
            self.assertEqual(data["doctype"], "Page")
            self.assertTrue((PAGES / folder / "__init__.py").exists())
            self.assertIn(f'frappe.pages["{route}"]', text(PAGE_JS[folder]))
            self.assertIn("Reckon Sales Agent User", {r["role"] for r in data["roles"]})

    def test_phone_width_and_keyboard_focus_are_styled(self):
        css = text(APP / "public" / "css" / "content.css")
        self.assertIn("focus-visible", css)
        self.assertIn("@media (max-width: 600px)", css)
        self.assertIn(".rsa-ct-cal", css)

    def test_pages_are_accessible_by_keyboard_and_screen_reader(self):
        cal = text(PAGE_JS["content_calendar"])
        for needle in ("altKey", "aria-live", "aria-label", "A day earlier", "Choose a time"):
            self.assertIn(needle, cal)
        studio = text(PAGE_JS["content_studio"])
        for needle in ('role="tablist"', "aria-selected", 'aria-live="polite"'):
            self.assertIn(needle, studio + text(SHARED["content_views"]))
        for key, path in PAGE_JS.items():
            self.assertIn("data-focus", text(path), key)


class SafetyTests(unittest.TestCase):
    def test_no_raw_html_sinks_and_no_eval(self):
        for key, path in ALL_JS.items():
            src = text(path)
            self.assertNotRegex(src, r"innerHTML|outerHTML|document\.write|insertAdjacentHTML|\beval\(|new Function\(", key)

    def test_no_screen_sends_a_company_or_shows_a_drive_id_a_key_or_a_signed_address(self):
        for key, path in ALL_JS.items():
            src = re.sub(r"/\*.*?\*/|//[^\n]*", "", text(path), flags=re.S)
            self.assertIsNone(re.search(r"company|tenant", src, re.I), key)
            self.assertNotIn("drive_file_id", src, key)
            self.assertIsNone(re.search(r"(client_secret|refresh_token|access_token|api_key|AIza[0-9A-Za-z_-]{10,}|sk-[A-Za-z0-9]{10,}|signed_url|X-Goog-Signature)", src), key)

    def test_browser_storage_holds_only_the_week_start_and_finished_request_ids(self):
        for key, path in ALL_JS.items():
            for m in re.finditer(r"localStorage\.(?:get|set)Item\(\s*\"(\w+)\"", text(path)):
                self.assertIn(m.group(1), ("rsa_ct_weekstart", "rsa_ct_picdone"), key)

    def test_ai_buttons_handle_the_limit_and_nothing_is_posted_by_a_click_alone(self):
        for key in ("content_hub", "content_ideas", "content_studio"):
            self.assertIn("isAiLimit", text(PAGE_JS[key]), key)
        studio = text(PAGE_JS["content_studio"])
        for needle in ("this.confirm(", "approve_item", "publish_now", "cancel_item"):
            self.assertIn(needle, studio)
        self.assertNotRegex(text(PAGE_JS["content_studio"]) + text(PAGE_JS["content_hub"]), r"setInterval|auto_?approve")

    def test_the_preview_says_it_is_close_not_exact(self):
        self.assertIn("Close, not exact", text(SHARED["content_views"]))

    def test_the_composer_warns_that_editing_after_approval_clears_it(self):
        self.assertIn("the approval is cleared", text(PAGE_JS["content_studio"]))

    def test_legacy_posts_are_read_only_on_the_calendar(self):
        self.assertIn("legacy", text(SHARED["content_cal"]))
        self.assertIn("lockedReason", text(PAGE_JS["content_calendar"]))


class WordsTests(unittest.TestCase):
    BANNED = re.compile(r"\b(job id|trace|payload|endpoint|OAuth|token|API|JSON|idempotenc|tenant|aspect ratio|provider|Frappe|LLM|prompt|storyboard|FFmpeg|codec|TTS|STT|webhook|fingerprint)\b", re.I)

    def strings(self):
        found = []
        for path in ALL_JS.values():
            found += re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"', text(path))
        return list(dict.fromkeys(found))

    def test_visible_text_has_no_jargon_or_all_caps(self):
        strings = self.strings()
        self.assertGreater(len(strings), 200)
        for s in strings:
            self.assertIsNone(self.BANNED.search(s), s)
            self.assertNotRegex(s, r"\b[A-Z_]{4,}\b", s)

    def test_every_label_has_a_bangla_translation_with_the_same_placeholders(self):
        with open(APP / "translations" / "content_bn.csv", encoding="utf-8", newline="") as fh:
            rows = [r for r in csv.reader(fh) if r]
        have = {}
        for r in rows:
            self.assertEqual(len(r), 2, r)
            self.assertNotIn(r[0], have, f"duplicate: {r[0]}")
            have[r[0]] = r[1]
        missing = [s for s in self.strings() if not have.get(s)]
        self.assertEqual(missing, [])
        for s in self.strings():
            self.assertEqual(sorted(re.findall(r"\{\d+\}", s)), sorted(re.findall(r"\{\d+\}", have[s])), s)
        self.assertEqual([k for k in have if k not in self.strings()], [], "translations for strings no screen uses")


class TestPostFromIsNeverPreselected(unittest.TestCase):
    """The account dropdown starts empty when two or more pages are connected, and approving or posting needs a choice."""

    def setUp(self):
        self.js = text(PAGE_JS["content_studio"])

    def test_an_empty_choice_is_shown_and_not_a_customer_page(self):
        self.assertIn('value="" selected disabled>${e(__("Choose where to post"))}', self.js)

    def test_approve_schedule_and_post_are_disabled_until_a_page_is_chosen(self):
        # The rule itself (content_pics.js actionState) is run by the Node harness; here the page must use it for every button.
        for label, key in (("Approve this version", "approve"), ("Choose a time and schedule", "schedule"), ("Post it now", "publish"), ("Try again", "publish")):
            self.assertIn(f'__("{label}")', self.js)
            self.assertIn(f"A.{key}.off", self.js)
        self.assertIn("Pc().actionState(", self.js)

    def test_the_confirm_steps_name_the_page_in_plain_words(self):
        self.assertIn('__("This will post to the {0}: {1}"', self.js)
        for noun in ("Facebook Page", "Instagram account", "LinkedIn page", "X account", "TikTok account", "YouTube channel"):
            self.assertIn(f'__("{noun}")', self.js)
        self.assertGreaterEqual(self.js.count("this.whereHtml()"), 2)       # approve and schedule dialogs
        self.assertIn(", true, __(\"Not yet\")),", self.js)                                  # post-now confirm asks for the page line

    def test_the_new_words_are_translated(self):
        rows = list(csv.reader((APP / "translations" / "content_bn.csv").open(encoding="utf-8")))
        have = {r[0] for r in rows if len(r) > 1 and r[1].strip()}
        for word in ("Choose where to post", "This will post to the {0}: {1}", "{0}: choose where to post.", "Facebook Page"):
            self.assertIn(word, have)


class HardeningTests(unittest.TestCase):
    def test_a_move_is_sent_as_an_exact_moment_and_the_server_refusals_are_explained(self):
        cal = text(PAGE_JS["content_calendar"])
        self.assertIn("res.iso", cal)
        self.assertIn("plainError", cal)
        self.assertIn("missingAccount", cal)
        self.assertIn("this.moving", cal)  # a second drop while the first is saving is ignored
        self.assertIn("ok.iso", text(PAGE_JS["content_studio"]))

    def test_the_picture_flow_asks_the_cost_first_and_every_failure_offers_try_again(self):
        studio = text(PAGE_JS["content_studio"]) + text(SHARED["content_pics"])
        self.assertIn("confirm: 0", studio)
        self.assertIn("costDialog", studio)
        for needle in ('data-media="carousel"', "data-dropproblem", "qualityFailed", "mediaFailed", "budgetText", "Try again"):
            self.assertIn(needle, studio)

    def test_a_reload_brings_back_the_pictures_being_made_for_the_post(self):
        studio = text(PAGE_JS["content_studio"])
        self.assertIn("media_requests", studio)
        self.assertIn("restoreJobs", studio)
        self.assertIn("pollPics(true)", studio)

    def test_ideas_move_between_lists_and_the_library_asks_before_deleting(self):
        self.assertIn("update_idea", text(PAGE_JS["content_ideas"]))
        self.assertIn("this.busy", text(PAGE_JS["content_ideas"]))
        self.assertIn("frappe.confirm", text(PAGE_JS["content_library"]))
        self.assertIn("cannot be undone", text(PAGE_JS["content_library"]))


if __name__ == "__main__":
    unittest.main()


class TestCalendarMoveSendsWhatItSaw(unittest.TestCase):
    def test_a_move_sends_revision_and_modified_and_stale_is_a_known_code(self):
        page = (PAGES / "content_calendar" / "content_calendar.js").read_text(encoding="utf-8")
        core = (JSDIR / "content_core.js").read_text(encoding="utf-8")
        self.assertIn("revision: x.revision", page)
        self.assertIn("seen.revision = it.revision", page)
        self.assertIn("seen.modified = it.modified", page)
        self.assertIn('"content_stale"', core)


class TestBanglaFollowsTheChosenLanguage(unittest.TestCase):
    """Month names, weekday names and the one server-written advice line must read in the person's language."""

    def test_calendar_month_heading_and_dates_use_the_desk_language(self):
        page = (PAGES / "content_calendar" / "content_calendar.js").read_text(encoding="utf-8")
        core = (JSDIR / "content_core.js").read_text(encoding="utf-8")
        self.assertIn("toLocaleDateString(C().localeTag()", page)
        self.assertNotIn("toLocaleDateString(undefined", page + core)
        self.assertIn("frappe.boot.lang", core)

    def test_best_time_weekdays_and_need_data_advice_are_translated_with_rows(self):
        perf = (PAGES / "content_performance" / "content_performance.js").read_text(encoding="utf-8")
        self.assertIn("dayName(s.day", perf)
        self.assertIn("adviceText(r)", perf)
        rows = {}
        for name in ("content_bn.csv", "bn.csv"):
            with open(APP / "translations" / name, encoding="utf-8", newline="") as f:
                rows[name] = {r[0]: r[1] for r in csv.reader(f) if len(r) >= 2}
        advice = "There are only {0} posts with numbers so far. Publish a few more, or import your numbers from a spreadsheet, and advice will appear here."
        for name, table in rows.items():
            self.assertIn(advice, table, name)
            self.assertIn("{0}", table[advice], name)
            for day in ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"):
                self.assertTrue(table.get(day), f"{name}: {day}")
        # the server sentence the page rewrites must still start the way the page expects
        py = (APP / "content_studio" / "metrics.py").read_text(encoding="utf-8")
        self.assertIn('f"There are only {len(posts)} posts with numbers so far. ', py)
        self.assertIn("There are only (\\d+) posts with numbers so far", perf)


class TestHubReadsWhatTheServerSends(unittest.TestCase):
    """The hub must read the fields hub_summary returns (counts, best_last_week, channels[].state/accounts)."""

    def setUp(self):
        self.js = text(PAGE_JS["content_hub"])
        self.py = (APP / "content_studio" / "plan.py").read_text(encoding="utf-8")

    def test_counts_come_from_the_counts_block_with_the_server_names(self):
        for key in ("pending_approval", "scheduled_next_7_days", "failed", "ideas_new"):
            self.assertIn(f'"{key}"', self.py)
            self.assertIn(f'n("{key}")', self.js)
        self.assertIn("s.counts", self.js)
        self.assertIn("s.best_last_week", self.js)

    def test_channel_badges_use_state_and_accounts_not_fields_the_server_never_sends(self):
        self.assertIn('c.state === "connected"', self.js)
        self.assertIn('c.state === "needs_reconnect"', self.js)
        self.assertIn("c.accounts", self.js)
        self.assertNotIn("c.connected", self.js)
        self.assertNotIn("s.best_post", self.js)


class TestFollowUpRound(unittest.TestCase):
    """What the browser pass found, kept from coming back."""

    def test_every_refusal_code_the_page_explains_is_one_the_server_can_send(self):
        core = text(SHARED["content_core"])
        block = core[core.index("const CODES = {"):core.index("// A refusal that means")]
        codes = set(re.findall(r"\b(content_\w+):", block))
        server = "".join(p.read_text(encoding="utf-8") for p in (APP / "content_studio").glob("*.py"))
        server += text(MODULES["content"]) + text(MODULES["ai"])
        self.assertTrue(codes)
        for code in codes:
            self.assertIn(f'"{code}"', server, f"the page explains {code}, but the server never sends it")

    def test_the_composer_loads_the_picture_rules_and_every_page_shares_one_version(self):
        self.assertIn("content_pics.js", text(PAGE_JS["content_studio"]))
        versions = {re.search(r'const V = "(\?v=[^"]+)"', text(p)).group(1) for p in PAGE_JS.values()}
        self.assertEqual(len(versions), 1, versions)

    def test_after_a_move_focus_returns_to_the_moved_post(self):
        js = text(PAGE_JS["content_calendar"])
        self.assertIn("focusTarget()", js)
        self.assertIn("this.focusName = name", js)
        self.assertRegex(js, r'data-day="\$\{e\(d\.date\)\}" tabindex="-1"')

    def test_the_performance_page_shows_freshness_weeks_and_notes(self):
        js = text(PAGE_JS["content_performance"])
        for piece in ("Vw().freshness(p.freshness)", "Vw().notes(p.notes)", "Vw().weekly(p.weekly)", "rate_known === false"):
            self.assertIn(piece, js)

