"""LA3: alert rules for lead discovery, the dead-letter reason format, and static checks of the API and the tab."""
import ast
import csv
import pathlib
import re
import sys
import types
import unittest
from unittest import mock

from reckon_sales_agent.observability.alerts import Thresholds, evaluate_leads

APP = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"


class AlertRuleTests(unittest.TestCase):
    def test_quiet_when_nothing_is_wrong(self):
        self.assertEqual(evaluate_leads({"dead_letters": 3, "yield_drops": [], "paused_sources": []}), [])
        self.assertEqual(evaluate_leads(None), [])

    def test_a_paused_provider_alerts_at_platform_scope(self):
        out = evaluate_leads({"paused_sources": [{"provider": "brave", "failures": 5}]}, "platform")
        self.assertEqual([a.code for a in out], ["source_paused_brave"])
        self.assertEqual(out[0].scope, "platform")

    def test_a_yield_drop_alerts_the_company_with_counts_only(self):
        out = evaluate_leads({"yield_drops": [{"source": "google_places_api", "baseline": 21.2}]}, "Acme")
        self.assertEqual(out[0].code, "yield_drop_google_places_api")
        self.assertEqual(out[0].scope, "Acme")
        self.assertIn("21.2", out[0].message)

    def test_dead_letters_alert_only_at_the_threshold(self):
        t = Thresholds()
        self.assertEqual(evaluate_leads({"dead_letters": t.lead_dead_letters - 1}, "Acme", t), [])
        out = evaluate_leads({"dead_letters": t.lead_dead_letters}, "Acme", t)
        self.assertEqual(out[0].code, "lead_dead_letters")

    def test_each_alert_has_a_plain_action(self):
        out = evaluate_leads({"dead_letters": 50, "yield_drops": [{"source": "x", "baseline": 9}],
                              "paused_sources": [{"provider": "serpapi", "failures": 6}]}, "Acme")
        self.assertEqual(len(out), 3)
        self.assertTrue(all(a.action and a.message for a in out))


class DeadLetterFormatTests(unittest.TestCase):
    def test_reason_parsing(self):
        fake = types.ModuleType("frappe")
        fake._ = lambda s: s
        with mock.patch.dict(sys.modules, {"frappe": fake}):
            sys.modules.pop("reckon_sales_agent.leadstats.deadletter", None)
            from reckon_sales_agent.leadstats.deadletter import parse_reason

            self.assertEqual(parse_reason("row1|source_error|The source said | no"), ("source_error", "The source said | no"))
            self.assertEqual(parse_reason(""), ("source_error", ""))
            sys.modules.pop("reckon_sales_agent.leadstats.deadletter", None)


class ApiStaticTests(unittest.TestCase):
    source = (APP / "api_v1_leadstats.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    def functions(self):
        return {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)}

    def test_endpoints_are_whitelisted_with_methods_and_rate_limits(self):
        for name in ("get_overview", "get_queries", "list_failed_queries", "retry_query"):
            fn = self.functions()[name]
            decorators = " ".join(ast.unparse(d) for d in fn.decorator_list)
            self.assertIn("frappe.whitelist(methods=[", decorators, name)
            self.assertIn("rate_limit", decorators, name)
        self.assertIn("'POST'", " ".join(ast.unparse(d) for d in self.functions()["retry_query"].decorator_list))

    def test_no_endpoint_takes_a_company_from_the_browser(self):
        for name, fn in self.functions().items():
            self.assertNotIn("company", [a.arg for a in fn.args.args], name)

    def test_every_read_checks_roles_and_the_retry_checks_write_permission(self):
        for name in ("get_overview", "get_queries", "list_failed_queries", "retry_query"):
            self.assertIn("_require_viewer()", ast.get_source_segment(self.source, self.functions()[name]), name)
        self.assertIn('"write"', ast.get_source_segment(self.source, self.functions()["retry_query"]))


class TabStaticTests(unittest.TestCase):
    page = APP / "reckon_sales_agent" / "page" / "sales_analytics"
    js = (page / "sales_analytics.js").read_text(encoding="utf-8")

    def test_the_tab_calls_only_the_new_endpoints_and_sends_no_company(self):
        called = set(re.findall(r"api_v1_leadstats\.(\w+)", self.js)) | set(re.findall(r'call\("((?:get|list|retry)_\w+)', self.js))
        self.assertTrue({"get_overview", "list_failed_queries", "retry_query"} <= called)
        server = {n.name for n in ast.parse((APP / "api_v1_leadstats.py").read_text(encoding="utf-8")).body
                  if isinstance(n, ast.FunctionDef)}
        self.assertTrue(called <= server)
        self.assertNotRegex(self.js, r"api_v1_leadstats[^;]*company\s*:")

    def test_text_is_escaped_and_costs_never_show_zero_for_unknown(self):
        self.assertIn('v == null ? "–"', self.js)
        self.assertIn("e(f.reason", self.js)

    def test_every_new_screen_string_has_bangla(self):
        with (APP / "translations" / "leadstats_bn.csv").open(encoding="utf-8", newline="") as fh:
            known = {row[0] for row in csv.reader(fh) if row}
        with (APP / "translations" / "leadana_bn.csv").open(encoding="utf-8", newline="") as fh:
            known |= {row[0] for row in csv.reader(fh) if row}
        start = self.js.index("Source Analytics tab")
        end = self.js.index("stat tiles")
        strings = set(re.findall(r'__\("((?:[^"\\]|\\.)*)"', self.js[start:end]))
        strings.add("Overview")
        missing = sorted(s for s in strings if s not in known and s not in
                         {"Period", "Leads found", "Qualified", "Campaign", "Campaigns", "7 days", "30 days", "90 days", "180 days"})
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
