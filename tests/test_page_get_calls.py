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


if __name__ == "__main__":
    unittest.main()
