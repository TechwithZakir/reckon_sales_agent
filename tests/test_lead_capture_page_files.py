"""Save to Reckon token page and privacy page: static checks (no bench, no browser). Sprint LC4."""
import csv
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "reckon_sales_agent"
PAGE = APP / "reckon_sales_agent" / "page" / "lead_capture_tokens"
JS = (PAGE / "lead_capture_tokens.js").read_text(encoding="utf-8")
API = (APP / "api_v1_leadcapture.py").read_text(encoding="utf-8")
ADMIN = (APP / "api_v1_leadcapture_admin.py").read_text(encoding="utf-8")
WWW = APP / "www"


def whitelisted(source):
    """{function name: HTTP method} for every function with a methods=[...] whitelist."""
    return {name: method for method, name in re.findall(
        r"@frappe\.whitelist\([^)]*methods=\[\"(\w+)\"\][^)]*\)\n(?:@[^\n]+\n)*def (\w+)\(", source)}


def bn_keys():
    rows = {}
    for name in ("bn.csv", "sa_r2_bn.csv"):  # sa_r2_bn.csv: round 2 rows, until the lead merges them into bn.csv
        with open(APP / "translations" / name, encoding="utf-8", newline="") as fh:
            rows.update({row[0]: row[1] for row in csv.reader(fh) if len(row) >= 2})
    return rows


class PageFileTests(unittest.TestCase):
    def test_page_json_python_package_script_and_style(self):
        data = json.loads((PAGE / "lead_capture_tokens.json").read_text(encoding="utf-8"))
        self.assertEqual((data["doctype"], data["name"], data["page_name"]), ("Page", "lead-capture-tokens", "lead-capture-tokens"))
        self.assertEqual(data["module"], "Reckon Sales Agent")
        self.assertIn("Reckon Sales Agent User", {r["role"] for r in data["roles"]})
        self.assertTrue((PAGE / "__init__.py").exists())
        self.assertTrue((PAGE / "lead_capture_tokens.css").exists())
        self.assertIn('frappe.pages["lead-capture-tokens"].on_page_load', JS)

    def test_page_is_in_the_sidebar(self):
        side = json.loads((APP / "workspace_sidebar" / "sales_agent.json").read_text(encoding="utf-8"))
        links = [i for i in side["items"] if i.get("link_to") == "lead-capture-tokens"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["link_type"], "Page")


class ScriptSafetyTests(unittest.TestCase):
    def test_no_html_injection_apis(self):
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", ".html(", "document.write", "eval(", "$("):
            self.assertNotIn(bad, JS, bad)

    def test_secret_is_never_stored_or_put_in_a_url(self):
        for bad in ("localStorage", "sessionStorage", "set_route(\"lead", "console.log"):
            self.assertNotIn(bad, JS, bad)

    def test_company_is_never_sent(self):
        self.assertNotRegex(JS, r"company\s*:")

    def test_api_calls_match_the_server(self):
        desk = whitelisted(API)
        admin = whitelisted(ADMIN)
        self.assertIn("API = \"reckon_sales_agent.api_v1_leadcapture.\"", JS)
        self.assertIn("ADMIN = \"reckon_sales_agent.api_v1_leadcapture_admin.\"", JS)
        called_api = set(re.findall(r"this\.call\(API, \"(\w+)\"", JS))
        called_admin = set(re.findall(r"this\.call\(ADMIN, \"(\w+)\"", JS))
        self.assertEqual(called_api, {"status", "list_tokens", "issue_token", "revoke_token", "revoke_all"})
        self.assertEqual(called_admin, {"set_enabled", "get_usage"})
        for name in called_api:
            self.assertIn(name, desk, name)
        for name in called_admin:
            self.assertIn(name, admin, name)
        # reads are GET and writes POST, as the contract says
        reads = set(re.search(r"const reads = \[(.*?)\]", JS).group(1).replace('"', "").replace(" ", "").split(","))
        for name, method in {**desk, **admin}.items():
            if name in called_api | called_admin:
                self.assertEqual(method == "GET", name in reads, name)

    def test_argument_names_match_the_server(self):
        self.assertRegex(API, r"def issue_token\(label")
        self.assertIn("{ label: name }", JS)
        self.assertRegex(API, r"def list_tokens\(all_users")
        self.assertIn("{ all_users: all }", JS)
        self.assertRegex(API, r"def revoke_token\(token_id")
        self.assertIn("{ token_id: t.token_id }", JS)
        self.assertRegex(API, r"def revoke_all\(user")
        self.assertIn("{ user: u }", JS)
        self.assertRegex(ADMIN, r"def set_enabled\(enabled")
        self.assertIn("{ enabled: on ? 1 : 0 }", JS)

    def test_admin_api_is_manager_only_and_never_reads_a_company_from_the_request(self):
        self.assertIn("may_manage", ADMIN)
        self.assertIn("current_company()", ADMIN)
        self.assertNotIn("form_dict", ADMIN)

    def test_every_label_has_a_bangla_row(self):
        have = bn_keys()
        labels = {m.replace('\\"', '"') for m in re.findall(r'__\("((?:[^"\\]|\\.)*)"', JS)}
        self.assertGreater(len(labels), 40)
        missing = sorted(x for x in labels if not have.get(x, "").strip())
        self.assertEqual(missing, [])
        self.assertIn("Chrome extension", have)  # the sidebar label


class PrivacyPageTests(unittest.TestCase):
    def setUp(self):
        self.html = (WWW / "lead-capture-privacy.html").read_text(encoding="utf-8")

    def test_files_exist_and_python_has_get_context(self):
        src = (WWW / "lead-capture-privacy.py").read_text(encoding="utf-8")
        compile(src, "lead-capture-privacy.py", "exec")
        self.assertIn("def get_context(context)", src)

    def test_page_parses_and_balances_tags(self):
        stack, void = [], {"meta", "br", "hr", "input", "link"}

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag not in void:
                    stack.append(tag)

            def handle_endtag(self, tag):
                if tag not in void:
                    assert stack and stack.pop() == tag, tag

        P().feed(self.html)
        self.assertEqual(stack, [])

    def test_limited_use_statement_and_required_facts(self):
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", self.html))
        for needle in ("will adhere to the Chrome Web Store User Data Policy, including the Limited Use requirements",
                       "controller", "processor", "do not sell", "no analytics", "Switch off", "info@reckon.tech",
                       "24 hours", "Draft", "lawyers"):
            self.assertIn(needle, text, needle)

    def test_bangla_half_is_present_and_marked_draft(self):
        self.assertIn('lang="bn"', self.html)
        self.assertIn("খসড়া", self.html)
        self.assertIn("নিয়ন্ত্রক", self.html)
        self.assertIn("প্রসেসর", self.html)
        self.assertIn("Limited Use", self.html.split('lang="bn"')[1])

    def test_no_scripts_trackers_or_external_resources(self):
        for bad in ("<script", "analytics", "gtag", "<img", "<iframe", "src="):
            self.assertNotIn(bad, self.html.lower().replace("no analytics", ""), bad)

    def test_store_listing_points_at_the_page(self):
        store = (ROOT / "extension" / "STORE.md").read_text(encoding="utf-8")
        self.assertIn("/lead-capture-privacy", store)
        self.assertNotIn("URL (placeholder)", store)


if __name__ == "__main__":
    unittest.main()
