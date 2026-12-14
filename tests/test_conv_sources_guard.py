"""CA5 criterion 9: the Chatwoot licence rules, checked by machine (``docs/conversation-agent/SOURCES.md`` section 8).

SRC-1 a file that says it is derived from Chatwoot is in the port log, with the full header
SRC-2 the port log names nothing from ``enterprise/`` and nothing Captain-adjacent (R2, R4)
SRC-3 no Chatwoot or Captain wording reaches a user: UI, widget, www, translations, DocType labels, emails, help text
SRC-4 no ``enterprise`` directory, Enterprise licence header or Chatwoot brand asset in the repository (R2, R7)
SRC-5 the notice and the source register are in place once anything is ported; licence and secret gates are wired
"""
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APP = ROOT / "reckon_sales_agent"
SOURCES = ROOT / "docs" / "conversation-agent" / "SOURCES.md"
SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".venv", "venv", "dist"}
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf", ".pdf", ".docx", ".zip", ".pyc", ".mp4"}
HEADER = re.compile(r"derived from Chatwoot", re.I)
BRAND = re.compile(r"chatwoot|captain", re.I)
SHA = re.compile(r"\b[0-9a-f]{40}\b")


def files(base, suffixes=None):
    for path in base.rglob("*"):
        if not path.is_file() or SKIP_DIRS & set(path.parts) or path.suffix.lower() in BINARY:
            continue
        if suffixes and path.suffix.lower() not in suffixes:
            continue
        yield path


def text_of(path):
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def port_rows():
    """Rows of the section 5 table: (upstream, commit, area, target)."""
    block = text_of(SOURCES).split("## 5. Port log", 1)[1].split("## 6.", 1)[0]
    rows = []
    for line in block.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and not set(line) <= set("|- ") and cells[0] not in ("Upstream path", "_none yet_") \
                and not cells[0].startswith("_"):
            rows.append(tuple(cells[:4]))
    return rows


def header_block(text):
    """The attribution header at the top of a ported file: the comment lines around "derived from Chatwoot"."""
    lines = text.splitlines()
    for i, line in enumerate(lines[:60]):
        if HEADER.search(line):
            return "\n".join(lines[max(0, i - 1):i + 4])
    return ""


class Register(unittest.TestCase):
    def test_the_sources_file_has_the_sections_the_guard_reads(self):
        text = text_of(SOURCES)
        for heading in ("## 3. Rules", "## 5. Port log", "## 6. Attribution text", "## 8. Guard test"):
            self.assertIn(heading, text)

    def test_every_file_with_the_derived_from_header_is_in_the_port_log(self):
        logged = {Path(target).as_posix() for *_x, target in port_rows()}
        stamped = []
        for base in (APP, ROOT / "e2e", ROOT / "scripts"):
            for path in files(base):
                if HEADER.search(text_of(path)[:3000]):
                    stamped.append(path.relative_to(ROOT).as_posix())
        missing = [p for p in stamped if p not in logged and not any(p.endswith(t) for t in logged)]
        self.assertEqual(missing, [], "ported files that are not in SOURCES.md section 5")

    def test_every_port_log_row_points_at_a_real_file_that_has_the_full_header(self):
        for upstream, commit, _area, target in port_rows():
            path = ROOT / target
            self.assertTrue(path.exists(), f"{target} is in the port log but missing")
            block = header_block(text_of(path))
            self.assertIn(upstream, block, f"{target}: header does not name {upstream}")
            self.assertTrue(SHA.search(block), f"{target}: header has no commit")
            self.assertRegex(commit, r"^[0-9a-f]{7,40}$", f"{target}: log row has no commit")
            self.assertIn("Copyright (c) 2017-2026 Chatwoot Inc.", block, target)
            self.assertIn("Modified by Reckon Technologies Ltd", text_of(path)[:4000], target)

    def test_the_port_log_names_nothing_from_enterprise_or_captain(self):
        for upstream, _commit, _area, target in port_rows():
            self.assertFalse(re.search(r"(^|/)enterprise(/|$)", upstream), f"R2: {upstream}")
            self.assertNotRegex(upstream.lower(), r"captain|copilot|embedding|sla_|applied_sla|custom_role", f"R2/R4: {upstream}")
            self.assertFalse(re.search(r"(^|/)enterprise(/|$)", target), target)

    def test_the_licence_area_of_every_row_is_core_and_not_enterprise(self):
        for upstream, _commit, area, _target in port_rows():
            self.assertNotIn("enterprise", area.lower(), upstream)

    def test_the_clean_room_features_have_no_port_row(self):
        clean_room = ("sla", "capacity", "assistant", "embedding", "semantic", "outcome", "custom_role", "captain")
        for upstream, _commit, _area, target in port_rows():
            for word in clean_room:
                self.assertNotIn(word, target.lower() + upstream.lower().replace("assignment", ""),
                                 f"{target} looks like a clean-room feature that was ported")


class Branding(unittest.TestCase):
    def shipped(self):
        for base in (APP,):
            yield from files(base)

    def user_visible_lines(self, path):
        """Lines of ``path`` minus the attribution header (the one place the name may appear)."""
        lines = text_of(path).splitlines()
        drop = set()
        for i, line in enumerate(lines):
            if HEADER.search(line):
                drop.update(range(max(0, i - 2), min(len(lines), i + 4)))
        return [(n + 1, line) for n, line in enumerate(lines) if n not in drop]

    def test_no_chatwoot_or_captain_wording_in_any_shipped_file(self):
        offenders = []
        for path in self.shipped():
            for number, line in self.user_visible_lines(path):
                if BRAND.search(line):
                    offenders.append(f"{path.relative_to(ROOT).as_posix()}:{number}")
        self.assertEqual(offenders, [], "R7: Chatwoot and Captain names appear only in the register, research and headers")

    def test_the_widget_the_www_pages_and_the_translations_are_clean_too(self):
        zones = [APP / "public", APP / "www", APP / "templates", APP / "translations"]
        zones += [p for p in APP.rglob("page") if p.is_dir()]
        seen = 0
        for zone in zones:
            if not zone.exists():
                continue
            for path in files(zone):
                seen += 1
                for number, line in self.user_visible_lines(path):
                    self.assertIsNone(BRAND.search(line), f"{path.relative_to(ROOT).as_posix()}:{number}")
        self.assertGreater(seen, 10, "the guard found almost no shipped UI files; the folder layout may have changed")

    def test_doctype_labels_and_help_text_are_clean(self):
        for path in files(APP, {".json"}):
            if "doctype" not in path.parts and "workspace" not in path.parts and "page" not in path.parts:
                continue
            try:
                data = json.loads(text_of(path))
            except ValueError:
                continue
            blob = json.dumps(data, ensure_ascii=False)
            self.assertIsNone(BRAND.search(blob), path.name)

    def test_the_assistant_is_never_called_by_the_vendor_product_name_in_a_message_to_a_user(self):
        for path in (APP / "conversations").rglob("*.py"):
            for number, line in enumerate(text_of(path).splitlines(), 1):
                self.assertNotRegex(line, r"(?i)\bcaptain\b", f"{path.name}:{number}")

    def test_no_chatwoot_brand_asset_is_shipped(self):
        for path in APP.rglob("*"):
            if path.is_file() and not SKIP_DIRS & set(path.parts):
                self.assertIsNone(BRAND.search(path.name), path.name)


class NoEnterprise(unittest.TestCase):
    def test_no_directory_called_enterprise_exists_in_the_repository(self):
        for path in ROOT.rglob("*"):
            if path.is_dir() and path.name.lower() == "enterprise" and not SKIP_DIRS & set(path.parts):
                self.fail(f"R2: {path.relative_to(ROOT)}")

    def test_no_file_carries_the_enterprise_licence_header(self):
        markers = ("chatwoot enterprise", "enterprise edition license", "ee license", "licensed under the chatwoot enterprise")
        for base in (APP, ROOT / "e2e", ROOT / "scripts", ROOT / "tests"):
            for path in files(base):
                if path.name == Path(__file__).name:
                    continue
                head = text_of(path)[:2500].lower()
                for marker in markers:
                    self.assertNotIn(marker, head, f"R2: {path.relative_to(ROOT)}")

    def test_no_code_refers_to_chatwoot_enterprise_hooks(self):
        patterns = ("prepend_mod_with", "Enterprise::", "enterprise/app", "extend_mod_with")
        for path in files(APP):
            body = text_of(path)
            for pattern in patterns:
                self.assertNotIn(pattern, body, f"R2: {path.relative_to(ROOT)}")

    def test_the_rules_the_guard_enforces_are_still_written_down(self):
        text = text_of(SOURCES)
        for rule in ("R2. Forbidden, always", "R4. Captain-adjacent", "R7. No branding"):
            self.assertIn(rule, text)


class Notices(unittest.TestCase):
    def ported(self):
        return bool(port_rows()) or any(HEADER.search(text_of(p)[:3000]) for p in files(APP))

    def test_the_notice_and_register_entries_exist_and_say_enterprise_is_excluded(self):
        notices = text_of(ROOT / "THIRD_PARTY_NOTICES.md")
        register = text_of(ROOT / "THIRD_PARTY_SOURCE_REGISTER.md")
        self.assertIn("Chatwoot (MIT Expat)", notices)
        self.assertIn("enterprise/", notices)
        self.assertIn("Copyright (c) 2017-2026 Chatwoot Inc.", notices)
        self.assertIn("MIT", register)
        self.assertIn("`enterprise/` is never used", register)
        self.assertIn("trademark", notices.lower())

    def test_a_ported_file_means_the_notice_no_longer_says_nothing_was_ported(self):
        notices = text_of(ROOT / "THIRD_PARTY_NOTICES.md")
        register = text_of(ROOT / "THIRD_PARTY_SOURCE_REGISTER.md")
        if self.ported():
            self.assertNotIn("Nothing has been ported from Chatwoot", notices)
            self.assertNotIn("No Chatwoot file is copied yet", register)

    def test_the_licence_allowlist_exists_and_allows_mit(self):
        data = json.loads(text_of(ROOT / ".github" / "license-allowlist.json"))
        self.assertTrue(any("mit" in a.lower() for a in data["allowed"]))
        self.assertFalse(any(word in a.lower() for a in data["allowed"] for word in ("agpl", "gpl-3", "proprietary")))

    def test_the_secret_scan_finds_nothing_in_the_conversation_agent_files(self):
        spec = importlib.util.spec_from_file_location("secret_scan_under_test", ROOT / "scripts" / "secret_scan.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["secret_scan_under_test"] = module
        spec.loader.exec_module(module)
        mine = [p for p in list((APP / "conversations").rglob("*.py")) + list((ROOT / "tests").glob("*conv*"))
                + list((ROOT / "e2e").glob("conv_*")) + [ROOT / "scripts" / "conv_load_test.py"]
                + list((APP / "observability").glob("conversations.py")) if p.is_file()]
        self.assertTrue(mine)
        found = module.scan(mine)
        self.assertEqual(found, [], "a secret-looking value in a conversation file (use an obvious fake marker)")


if __name__ == "__main__":
    unittest.main()
