"""Lead import v2: the Import tab, the endpoints' shape and Bangla coverage (static checks)."""

import ast
import csv
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.leadimport import classify, clean, errors, mapper, sheets  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"
JS = (APP / "reckon_sales_agent" / "page" / "capture_studio" / "capture_studio.js").read_text(encoding="utf-8")
API = ast.parse((APP / "api_leadimport.py").read_text(encoding="utf-8"))


def translations() -> set[str]:
    known: set[str] = set()
    for name in ("bn.csv", "leadimport_bn.csv", "leadconsent_bn.csv", "lead_r2_bn.csv", "lead_r3_bn.csv"):
        with (APP / "translations" / name).open(encoding="utf-8", newline="") as fh:
            known |= {row[0] for row in csv.reader(fh) if row}
    return known


def whitelisted():
    for node in API.body:
        if isinstance(node, ast.FunctionDef) and any("whitelist" in ast.unparse(d) for d in node.decorator_list):
            yield node


class EndpointShapeTests(unittest.TestCase):
    def test_no_endpoint_takes_a_company_from_the_browser(self):
        for node in whitelisted():
            params = {a.arg for a in node.args.args}
            self.assertFalse(params & {"company", "tenant"}, node.name)

    def test_writes_are_posts_and_need_a_manager(self):
        for node in whitelisted():
            source = ast.unparse(node)
            if node.name in ("preview", "start", "resume", "discard"):
                self.assertIn("methods=['POST']", ast.unparse(node.decorator_list[0]), node.name)
                self.assertIn("_require_manager()", source, node.name)
            else:  # reads load the job through the tenant check
                self.assertIn("get_tenant_doc", source, node.name)

    def test_page_calls_only_endpoints_that_exist(self):
        called = set(re.findall(r'F_IMPORT \+ "(\w+)"', JS))
        self.assertEqual(called - {n.name for n in whitelisted()}, set())
        self.assertNotRegex(JS, r"F_IMPORT[^;]*company\s*:")


class BanglaTests(unittest.TestCase):
    def test_every_import_tab_string_has_bangla(self):
        known = translations()
        section = JS[JS.index("// Import ---"):]
        strings = set(re.findall(r'__\("((?:[^"\\]|\\.)*)"', section))
        self.assertEqual(sorted(s for s in strings if s not in known), [])

    def test_every_message_the_server_shows_has_bangla(self):
        known = translations()
        messages = {clean.NO_NAME, clean.NO_CONTACT, clean.BAD_EMAIL, clean.BAD_PHONE, clean.BAD_WEBSITE,
                    *classify.REASONS.values(), sheets.NOT_A_SHEET, sheets.NOT_SHARED}
        source = (APP / "leadimport" / "service.py").read_text(encoding="utf-8")
        messages |= set(re.findall(r'"([^"]+)", counts, problems\)', source))  # job notes
        messages |= {mapper.validate_mapping(["email"]), mapper.validate_mapping(["business_name"])}
        self.assertEqual(sorted(m for m in messages if m not in known), [])
        self.assertTrue(errors.REASON_HEADER)  # the error file's own headings stay in English on purpose (spreadsheet columns)
