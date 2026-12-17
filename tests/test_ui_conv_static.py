"""Static checks for the Conversations inbox, settings and reports screens (sprint CA2).

No browser and no Frappe: JS syntax with node, the screen's function table against the server's whitelisted functions
and their GET/POST methods, no Company sent from the browser, plain-language labels with Bangla, loader versions.
"""
from __future__ import annotations

import ast
import csv
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reckon_sales_agent"
JS = APP / "public" / "js" / "conv"
PAGES = APP / "reckon_sales_agent" / "page"
NODE = shutil.which("node")
JS_FILES = sorted(JS.glob("*.js"))
LOADERS = [PAGES / n / f"{n}.js" for n in ("sales_inbox", "conversation_settings", "conversation_reports")]
STR = re.compile(r'__\(\s*"((?:[^"\\]|\\.)*)"')
JARGON = re.compile(r"\b(webhook|api|token|json|payload|endpoint|doctype|oauth|sdk|uuid|regex|iframe|null|schema)\b", re.I)
# Words that are fine in a business label although they match the jargon list in another sense.
ALLOWED_JARGON = {"api key"}


def _node_json(code: str):
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True, cwd=str(JS))
    return json.loads(out.stdout)


def server_functions() -> dict[str, dict[str, str]]:
    """module -> {function: GET|POST} read from the whitelist decorators."""
    found: dict[str, dict[str, str]] = {}
    for path in APP.glob("api_v1_conversations*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        funcs = {}
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and getattr(dec.func, "attr", "") == "whitelist":
                    methods = ["POST"]
                    for kw in dec.keywords:
                        if kw.arg == "methods":
                            methods = [ast.literal_eval(kw.value)][0]
                            methods = methods if isinstance(methods, list) else [methods]
                    funcs[node.name] = "GET" if methods == ["GET"] else "POST"
        found[path.stem] = funcs
    return found


def bangla() -> set[str]:
    have: set[str] = set()
    for name in ("bn.csv", "conv_ca2_bn.csv", "conv_ca6_bn.csv", "conv_qa1_bn.csv"):
        p = APP / "translations" / name
        if p.exists():
            with p.open(encoding="utf-8", newline="") as f:
                for row in csv.reader(f):
                    if len(row) >= 2 and row[1].strip():
                        have.add(row[0])
    return have


def labels() -> dict[str, set[str]]:
    out = {}
    for p in JS_FILES + LOADERS:
        out[p.name] = {m.encode().decode("unicode_escape") if "\\" in m else m for m in STR.findall(p.read_text(encoding="utf-8"))}
    return out


@unittest.skipUnless(NODE, "node is not installed")
class TestSyntax(unittest.TestCase):
    def test_every_file_parses(self):
        for p in JS_FILES + LOADERS:
            r = subprocess.run([NODE, "--check", str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{p.name}: {r.stderr}")


@unittest.skipUnless(NODE, "node is not installed")
class TestEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = _node_json("global.window={};const a=require('./conv_api.js');console.log(JSON.stringify(a.ENDPOINTS))")
        cls.server = server_functions()

    def test_table_is_not_empty(self):
        self.assertGreater(len(self.table), 50)

    def test_names_and_methods_match_the_server(self):
        wrong = []
        for key, row in self.table.items():
            module, fn, method = row[0], row[1], row[2]
            soon = len(row) > 3 and row[3] == "soon"
            funcs = self.server.get(module)
            if funcs is None or fn not in funcs:
                if not soon and funcs is not None and module != "api_v1_conversations_ai":
                    wrong.append(f"{key}: {module}.{fn} is not a whitelisted function")
                continue
            if funcs[fn] != method:
                wrong.append(f"{key}: {fn} is {funcs[fn]} on the server but {method} here")
        self.assertEqual(wrong, [])

    def test_reads_are_get_and_writes_are_post(self):
        for key, row in self.table.items():
            read = re.match(r"(list|get|rep|contactPanel)", key) is not None
            self.assertEqual(row[2], "GET" if read else "POST", key)

    def test_no_company_is_sent(self):
        for p in JS_FILES:
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\b(company|tenant)\s*:", text), f"{p.name} sends a company")

    def test_get_calls_use_the_frappe_type_get(self):
        text = (JS / "conv_api.js").read_text(encoding="utf-8")
        self.assertIn("type: http", text)
        self.assertNotRegex(text, r"frappe\.xcall\(")


class TestLabels(unittest.TestCase):
    def test_every_label_has_bangla(self):
        have = bangla()
        missing = sorted({s for ss in labels().values() for s in ss if s not in have})
        self.assertEqual(missing, [], f"{len(missing)} labels without Bangla")

    def test_plain_language(self):
        bad = []
        for name, ss in labels().items():
            for s in ss:
                m = JARGON.search(s)
                if m and m.group(0).lower() not in ALLOWED_JARGON:
                    bad.append(f"{name}: {s}")
        self.assertEqual(bad, [])

    def test_placeholders_kept_in_bangla(self):
        rows = {}
        with (APP / "translations" / "bn.csv").open(encoding="utf-8", newline="") as f:
            for row in csv.reader(f):
                rows[row[0]] = row[1]
        self.assertGreater(len(rows), 3000)  # CA2 strings were merged into bn.csv by the lead
        for en, bn in rows.items():
            self.assertEqual(sorted(re.findall(r"\{[^}]*\}", en)), sorted(re.findall(r"\{[^}]*\}", bn)), en)


class TestRequireFileType(unittest.TestCase):
    def test_every_required_url_ends_with_its_extension(self):
        """Frappe v16 frappe.require reads the file type from the END of the URL: "x.js?v=1" leaves the page blank (seen on
        erpdev). The version must come before the extension."""
        pages = (APP / "reckon_sales_agent" / "page")
        for name in ("sales_inbox", "conversation_reports", "conversation_settings"):
            text = (pages / name / f"{name}.js").read_text(encoding="utf-8")
            for match in re.finditer(r'"((?:js|css)/[^"]+\.(js|css))"\s*\+\s*V\b(?!\s*\+\s*"\.(?:js|css)")', text):
                self.fail(f"{name}: {match.group(1)} needs + V + \".{match.group(2)}\"")


class TestWiring(unittest.TestCase):
    def test_loaders_use_one_version_and_existing_files(self):
        versions = set()
        for p in LOADERS:
            text = p.read_text(encoding="utf-8")
            versions.update(re.findall(r'V\s*=\s*"(\?v=[^"]+)"', text))
            for rel in re.findall(r'"(/assets/reckon_sales_agent/[^"]+)"', text):
                self.assertTrue((APP / "public" / rel.split("/assets/reckon_sales_agent/")[1]).exists(), rel)
        self.assertEqual(len(versions), 1, versions)
        self.assertIn(f'rc.V = "{next(iter(versions))}"', (JS / "conv_i18n.js").read_text(encoding="utf-8"))

    def test_realtime_event_matches_the_server(self):
        const = (APP / "constants.py").read_text(encoding="utf-8")
        m = re.search(r'CONV_REALTIME_EVENT\s*=\s*"([^"]+)"', const)
        self.assertIsNotNone(m)
        self.assertIn(f'rc.EVENT = "{m.group(1)}"', (JS / "conv_i18n.js").read_text(encoding="utf-8"))

    def test_page_json_is_valid_and_bumped(self):
        for n in ("sales_inbox", "conversation_settings", "conversation_reports"):
            data = json.loads((PAGES / n / f"{n}.json").read_text(encoding="utf-8"))
            self.assertEqual(data["doctype"], "Page")
            self.assertTrue(data["modified"] >= "2026-12-14", n)
            self.assertTrue(data.get("roles"), n)

    def test_dark_theme_is_tokens_only(self):
        css = (APP / "public" / "css" / "conv.css").read_text(encoding="utf-8")
        self.assertIn('[data-theme="dark"]', css)
        self.assertIn("--aura-accent", css)

    def test_copilot_contract_events(self):
        text = (JS / "conv_composer.js").read_text(encoding="utf-8")
        self.assertIn("conv:copilot:suggest", text)
        self.assertIn("conv:copilot:use", text)

    def test_icons_sprite_has_every_icon_used(self):
        sprite = (APP / "public" / "images" / "conv" / "icons.svg").read_text(encoding="utf-8")
        have = set(re.findall(r'id="(cv-[a-z0-9-]+)"', sprite))
        used = set()
        for p in JS_FILES:
            used |= set(re.findall(r'icon\(\s*"([a-z0-9-]+)"', p.read_text(encoding="utf-8")))
        missing = sorted(f"cv-{u}" for u in used if f"cv-{u}" not in have)
        self.assertEqual(missing, [])

    def test_step_and_row_selects_have_names_and_phone_header_wraps(self):
        """erpdev QA: unnamed macro/rule/hours selects (screen readers) and a thread title one letter wide at 390 px."""
        st = (JS / "conv_settings.js").read_text(encoding="utf-8")
        for label in ("Choose a value", "What to check", "How to compare", "Day of the week"):
            self.assertIn(f'__("{label}")', st)
        self.assertNotRegex(st, r'sel\("r-(f|o|w)", [^)]*\)\)?\}')  # every row select passes its name as the last argument
        css = (APP / "public" / "css" / "conv.css").read_text(encoding="utf-8")
        phone = css.split(".cv-thead { position: sticky;", 1)[1].split("\n", 3)
        self.assertIn("flex-wrap: wrap", phone[0])
        self.assertIn("calc(100% - 60px)", css)

    def test_rating_page_says_a_closed_link_is_invalid_on_load_and_hours_zone_has_a_value(self):
        rate = (APP / "public" / "js" / "rsa_rate.js").read_text(encoding="utf-8")
        self.assertIn("if (boot.closed)", rate)
        self.assertLess(rate.index("if (boot.closed)"), rate.index('send.addEventListener("click"'))
        self.assertIn("This link is no longer valid.", rate)
        page = (APP / "www" / "rate" / "index.py").read_text(encoding="utf-8")
        self.assertIn('"closed": not csat.link_open_for_token(token)', page)
        st = (JS / "conv_settings.js").read_text(encoding="utf-8")
        self.assertIn('req: 1, def: localZone()', st)

    def test_folded_menu_can_always_be_opened_again(self):
        """Owner bug: the folded left pane vanished and nothing could bring it back."""
        css = (APP / "public" / "css" / "conv.css").read_text(encoding="utf-8")
        # No rule may hide the whole menu column outside the small-screen overlay.
        self.assertNotRegex(css, r"\.cv\.rail-folded \.cv-rail\s*\{\s*display:\s*none")
        wide_css = css.split("@media (min-width: 1280px)", 1)[1].split("\n}\n", 1)[0]
        self.assertIn(".cv.rail-folded { --cv-rail: 48px; }", wide_css)
        self.assertIn(".cv.rail-folded .cv-rail-unfold { display: inline-flex; }", wide_css)
        # The button that is always reachable keeps its place in the same top row, with a name for screen readers.
        lst = (JS / "conv_list.js").read_text(encoding="utf-8")
        self.assertIn('data-act="unfold-rail" aria-expanded="false" aria-label="${e(__("Show the menu"))}"', lst)
        self.assertIn('data-act="fold-rail" aria-expanded="true" aria-label="${e(__("Hide the menu"))}"', lst)
        app = (JS / "conv_app.js").read_text(encoding="utf-8")
        self.assertIn('case "fold-rail": case "unfold-rail":', app)
        self.assertIn(".focus()", app.split('case "unfold-rail"', 1)[1][:600])  # focus stays on the toggle

    def test_layout_can_be_reset_and_is_translated(self):
        app = (JS / "conv_app.js").read_text(encoding="utf-8")
        self.assertIn("resetLayout()", app)
        self.assertIn('primary_action_label: __("Reset layout")', app)
        bn = (APP / "translations" / "conv_ca2_bn.csv").read_text(encoding="utf-8")
        for label in ("Reset layout", "The screen layout was reset."):
            self.assertIn(label + ",", bn)


if __name__ == "__main__":
    unittest.main()
