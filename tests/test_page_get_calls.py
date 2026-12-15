"""Lead pages must call read-only (GET-only) endpoints with GET.

Frappe answers a POST to a method that allows only GET with "Not permitted", which a user sees as an empty page.
Found on the sandbox 2026-12-15: Coverage Map, Review queue and Analytics were all affected."""
import re
import unittest
from pathlib import Path

PAGES = Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "reckon_sales_agent" / "page"


def _read(name: str) -> str:
    return (PAGES / name / f"{name}.js").read_text(encoding="utf-8")


class PageGetCalls(unittest.TestCase):
    def test_every_get_call_names_the_get_type(self):
        for page in ("prospect_map", "sales_review"):
            src = _read(page)
            for m in re.finditer(r"frappe\.call\(\{[^}]*?\"(get_\w+)\"[^}]*\}", src):
                self.assertIn('type: "GET"', m.group(0), f"{page}: {m.group(1)} is read-only and must use GET")
        for m in re.finditer(r"frappe\.call\(\{[^}]*api_v1_provenance\.get_\w+[^}]*\}", _read("sales_review")):
            self.assertIn('type: "GET"', m.group(0))

    def test_generic_helpers_choose_get_for_reads(self):
        self.assertIn('/^(get|list)_/.test(method) ? "GET" : "POST"', _read("sales_review"))
        self.assertIn('/^(get|list)_/.test(method) ? "GET" : "POST"', _read("sales_analytics"))


    def test_no_browser_script_posts_to_a_get_only_function_by_its_full_name(self):
        """Every ``module.function`` string in the app's browser scripts that names a GET-only function must be called
        with GET (``type: "GET"``). File links under /api/method/ are plain links, not calls, and are skipped."""
        root = PAGES.parents[1]
        get_only = set()
        for f in list(root.glob("api*.py")) + list(root.glob("**/api*.py")):
            mod = f.relative_to(root.parent).with_suffix("").as_posix().replace("/", ".")
            for m in re.finditer(r"@frappe\.whitelist\(([^)]*)\)\s*\ndef (\w+)", f.read_text(encoding="utf-8")):
                if 'methods=["GET"]' in m.group(1):
                    get_only.add(f"{mod}.{m.group(2)}")
        self.assertGreater(len(get_only), 10)
        bad = []
        for js in root.glob("**/*.js"):
            src = js.read_text(encoding="utf-8")
            for name in get_only:
                for m in re.finditer(re.escape(name) + r"[\"'`]", src):
                    if src[max(0, m.start() - 12):m.start()].endswith("/api/method/"):
                        continue  # a file link, not a call
                    seg = src[max(0, m.start() - 120):m.end() + 260]
                    if not re.search(r"type:\s*[\"']GET|\"GET\"", seg):
                        bad.append(f"{js.name}: {name}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
