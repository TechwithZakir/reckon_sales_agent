"""Integrations page extension contract: the server hook merge (pure) and the JS registry (Node harness). No bench."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.integration_ext import merge_extension_data  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HARNESS = Path(__file__).resolve().parent / "integration_ext_harness.js"
PAGE_JS = ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "page" / "sales_channels" / "sales_channels.js"
NODE = shutil.which("node")


class MergeExtensionDataTests(unittest.TestCase):
    def table(self, **fns):
        return lambda path: fns[path]

    def test_no_hook_gives_empty(self):
        for none in (None, [], ()):
            self.assertEqual(merge_extension_data(none, "Acme", self.table()), {})

    def test_good_functions_merge_by_top_level_key_and_get_the_company(self):
        seen = []

        def a(company):
            seen.append(company)
            return {"shop": {"stores": 1}}

        def b(company):
            seen.append(company)
            return {"courier": {"n": 2}}

        out = merge_extension_data(["a", "b"], "Acme", self.table(a=a, b=b))
        self.assertEqual(out, {"shop": {"stores": 1}, "courier": {"n": 2}})
        self.assertEqual(seen, ["Acme", "Acme"])

    def test_a_single_path_string_is_accepted(self):
        self.assertEqual(merge_extension_data("a", "C", self.table(a=lambda c: {"k": c})), {"k": "C"})

    def test_bad_extensions_are_skipped_and_reported(self):
        errors = []

        def boom(company):
            raise RuntimeError("x")

        out = merge_extension_data(["boom", "notdict", "missing", "good"], "C", lambda p: {
            "boom": boom, "notdict": lambda c: [1], "good": lambda c: {"ok": 1}}[p],
            lambda path, exc: errors.append(path))
        self.assertEqual(out, {"ok": 1})
        self.assertEqual(errors, ["boom", "notdict", "missing"])

    def test_a_failing_error_logger_does_not_break_the_page(self):
        def bad_log(path, exc):
            raise RuntimeError("log down")

        out = merge_extension_data(["x"], "C", lambda p: (_ for _ in ()).throw(ImportError(p)), bad_log)
        self.assertEqual(out, {})

    def test_overview_wires_the_hook_and_company_from_the_server(self):
        source = (ROOT / "reckon_sales_agent" / "api_channels.py").read_text(encoding="utf-8")
        self.assertIn('frappe.get_hooks("sales_agent_integration_data")', source)
        self.assertIn('"ext": _extension_data(company)', source)
        self.assertIn("company = current_company()", source)


@unittest.skipUnless(NODE, "node is not installed")
class PageScriptTests(unittest.TestCase):
    def test_script_parses(self):
        r = subprocess.run([NODE, "--check", str(PAGE_JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_extension_contract(self):
        r = subprocess.run([NODE, str(HARNESS)], capture_output=True, text=True, timeout=60)
        self.assertTrue(r.stdout, r.stderr)
        results = json.loads(r.stdout)
        self.assertEqual({k: v for k, v in results.items() if v != "ok"}, {})
        self.assertGreaterEqual(len(results), 6)


if __name__ == "__main__":
    unittest.main()
