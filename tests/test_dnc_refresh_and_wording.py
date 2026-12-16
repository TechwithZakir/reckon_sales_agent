"""Direct writes of do_not_contact re-check campaign members (they skip the doc_events hook), and the consent wording
shown on the import screen, in the Review queue and in the Chrome extension."""
import csv
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
PAGES = ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "page"


def frappe_stub(rows):
    """A tiny frappe: get_all returns the prospect names for the filters, db.set_value records writes."""
    f = types.ModuleType("frappe")
    f._ = lambda s: s
    f.whitelist = lambda **kw: (lambda fn: fn)
    f.throw = lambda msg, exc=None: (_ for _ in ()).throw(Exception(msg))
    f.PermissionError = PermissionError
    f.writes = []
    f.get_all = lambda doctype, filters=None, pluck=None, **kw: list(rows)
    f.db = types.SimpleNamespace(set_value=lambda *a, **kw: f.writes.append(a), get_value=lambda *a, **kw: None)
    return f


class DirectWrites(unittest.TestCase):
    def setUp(self):
        self.refreshed = []
        self.f = frappe_stub(["P-1", "P-2"])
        order = []
        self.order = order
        self.f.db.set_value = lambda *a, **kw: order.append(("write", a[1], a[2]))
        refresh = types.ModuleType("reckon_sales_agent.campaigns.eligibility_refresh")
        refresh.refresh_quietly = lambda name: order.append(("refresh", name))
        suppression = types.ModuleType("reckon_sales_agent.campaigns.suppression")
        suppression.suppress = lambda *a, **kw: None
        normalize = types.ModuleType("reckon_sales_agent.discovery.normalize")
        normalize.normalize_email = lambda v: (v or "").strip().lower()
        normalize.normalize_phone = lambda v: "".join(c for c in (v or "") if c.isdigit())
        chat = types.ModuleType("reckon_sales_agent.agents.chat")
        chat.receive_chat = lambda *a, **kw: None
        mods = {"frappe": self.f, "reckon_sales_agent.campaigns.eligibility_refresh": refresh,
                "reckon_sales_agent.campaigns.suppression": suppression,
                "reckon_sales_agent.discovery.normalize": normalize, "reckon_sales_agent.agents.chat": chat}
        for name in ("api_studio", "tenant", "usage", "campaigns.people", "campaigns.person_store",
                     "campaigns.segment_service", "campaigns.tags", "campaigns.tag_service"):
            module = types.ModuleType("reckon_sales_agent." + name)
            module.__getattr__ = lambda attr: mock.MagicMock()
            mods["reckon_sales_agent." + name] = module
        mods["reckon_sales_agent.tenant"].current_company = lambda: "Acme"
        patcher = mock.patch.dict(sys.modules, mods)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("reckon_sales_agent.api_public", "reckon_sales_agent.providers.sms"):
            sys.modules.pop(name, None)
            self.addCleanup(sys.modules.pop, name, None)

    def test_unsubscribe_refreshes_each_prospect_after_its_write(self):
        from reckon_sales_agent import api_public
        out = api_public.person_unsubscribe("A@x.example")
        self.assertTrue(out["unsubscribed"])
        self.assertEqual(self.order, [("write", "P-1", "do_not_contact"), ("refresh", "P-1"),
                                     ("write", "P-2", "do_not_contact"), ("refresh", "P-2")])

    def test_sms_stop_refreshes_each_prospect_after_its_write(self):
        from reckon_sales_agent.providers import sms
        self.assertIsNone(sms.receive("Acme", "+8801700000000", "STOP", "m1"))
        self.assertEqual(self.order, [("write", "P-1", "do_not_contact"), ("refresh", "P-1"),
                                     ("write", "P-2", "do_not_contact"), ("refresh", "P-2")])

    def test_sms_other_text_does_not_refresh(self):
        from reckon_sales_agent.providers import sms
        sms.receive("Acme", "+8801700000000", "hello", "m2")
        self.assertEqual(self.order, [])

    def test_no_direct_do_not_contact_write_is_left_without_a_refresh(self):
        pattern = re.compile(r'set_value\([^)]*"do_not_contact"')
        for rel in ("api_public.py", "providers/sms.py", "api_conversations.py", "agents/compliance.py"):
            text = (ROOT / "reckon_sales_agent" / rel).read_text(encoding="utf-8")
            self.assertEqual(len(pattern.findall(text)), text.count("refresh_quietly("), rel)


class Wording(unittest.TestCase):
    def setUp(self):
        f = types.ModuleType("frappe")
        f._ = lambda s: s
        p = mock.patch.dict(sys.modules, {"frappe": f})
        p.start()
        self.addCleanup(p.stop)
        sys.modules.pop("reckon_sales_agent.dataprotection.wording", None)

    def test_texts_and_extension_scope(self):
        from reckon_sales_agent.dataprotection.wording import consent_wording
        w = consent_wording()
        for key in ("consent_source", "consent_date", "import_statement", "extension", "review_queue", "disclaimer"):
            self.assertTrue(w[key], key)
        from reckon_sales_agent.leadcapture import scopes
        self.assertTrue(scopes.allows("capture:write", "consent_wording"))
        self.assertTrue(scopes.allows("lookup:read", "consent_wording"))
        self.assertFalse(scopes.allows("", "consent_wording"))

    def test_bangla_file_is_valid(self):
        rows = list(csv.reader(open(ROOT / "reckon_sales_agent/translations/leadconsent_bn.csv", encoding="utf-8")))
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(len(row), 2, row)
            self.assertEqual(row[0].count("{0}"), row[1].count("{0}"), row[0])

    def test_screens_ask_with_get_and_fail_silently(self):
        for page in ("sales_review", "capture_studio"):
            src = (PAGES / page / f"{page}.js").read_text(encoding="utf-8")
            call = re.search(r'frappe\.call\(\{[^}]*get_consent_wording[^}]*\}\)\.then\(.*?\}, \(\) => \{\}\)', src, re.S)
            self.assertIsNotNone(call, page)
            self.assertIn('type: "GET"', call.group(0))
            self.assertIn("What we tell people when we contact them", src)

    def test_extension_api_function_and_popup(self):
        urls = (ROOT / "extension/src/urls.js").read_text(encoding="utf-8")
        self.assertIn("'consent_wording'", urls)
        self.assertIn('id="wording"', (ROOT / "extension/popup/popup.html").read_text(encoding="utf-8"))
        api = (ROOT / "reckon_sales_agent/api_v1_leadcapture.py").read_text(encoding="utf-8")
        self.assertRegex(api, r"def consent_wording\(\):")


if __name__ == "__main__":
    unittest.main()
