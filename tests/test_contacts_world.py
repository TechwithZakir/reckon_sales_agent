"""'Find emails for approved leads' end to end on a fake world: fake Frappe, fake website fetcher (no bench, no network).

Checks the real autopilot doer and the real contact finder: a lead whose robots.txt disallows us is skipped and the
reason recorded; a readable site gives its email; robots.txt that cannot be read fails closed; nothing is ever sent.
"""
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.research.url_safety import FetchError, FetchResult  # noqa: E402

PAGES = {
    "https://open.com/robots.txt": "User-agent: *\nDisallow: /private\n",
    "https://open.com/": "<html><body>Hello</body></html>",
    "https://open.com/contact": "<html><body>Write to <a href='mailto:sales@open.com'>sales@open.com</a></body></html>",
    "https://closed.com/robots.txt": "User-agent: *\nDisallow: /\n",
    "https://closed.com/": "<html>secret@closed.com</html>",
    "https://down.com/robots.txt": FetchError("server error", status=503, transient=True),
    "https://down.com/": "<html>info@down.com</html>",
}


class FakeProspect:
    def __init__(self, name, website):
        self.name, self.website, self.company = name, website, "acme"
        self.phone = self.crm_lead = None
        self.provenance_json = "{}"
        self.contact_checked_on = None
        self.email = None

    def db_set(self, key, value=None):
        for k, v in (key if isinstance(key, dict) else {key: value}).items():
            setattr(self, k, v)


class ContactsWorld(unittest.TestCase):
    def setUp(self):
        self.prospects = {n: FakeProspect(n, f"https://{n}.com") for n in ("open", "closed", "down")}
        self.fetched, self.activity = [], []
        frappe = types.ModuleType("frappe")
        frappe.get_doc = lambda doctype, name: self.prospects[name]
        frappe.get_all = lambda *a, **k: list(self.prospects)
        frappe.db = SimpleNamespace(commit=lambda: None)
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: "2026-12-22 10:00:00"
        utils.add_days = lambda d, n: d
        utils.nowdate = lambda: "2026-12-22"
        frappe.utils = utils
        usage = types.ModuleType("reckon_sales_agent.usage")
        usage.platform_settings = lambda: SimpleNamespace(user_agent="ReckonSalesAgent/1.0", fetch_timeout=5, max_page_kb=64)
        usage.remaining = lambda company, kind: 100
        usage.reserve = lambda *a, **k: None
        usage.log_activity = lambda company, action, doc, text="", **k: self.activity.append((doc.name, action, text))
        patcher = mock.patch.dict(sys.modules, {"frappe": frappe, "frappe.utils": utils, "reckon_sales_agent.usage": usage})
        patcher.start()
        self.addCleanup(patcher.stop)

        def fake_fetch(url, **kwargs):
            self.fetched.append(url)
            page = PAGES.get(url)
            if isinstance(page, Exception):
                raise page
            if page is None:
                raise FetchError("not found", status=404, transient=False)
            return FetchResult(url, 200, "text/html", page, False)

        for target in ("reckon_sales_agent.research.url_safety.fetch",):
            p = mock.patch(target, fake_fetch)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("time.sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)

    def run_step(self):
        from reckon_sales_agent.agents.orchestrator import DOERS, Step

        step = Step("Research", "find_contacts", "do", "Find emails for approved leads")
        return DOERS["find_contacts"]("acme", step)

    def test_the_autopilot_step_runs_and_respects_robots(self):
        summary = self.run_step()
        self.assertEqual(summary, "1 of 3 found")
        self.assertEqual(self.prospects["open"].email, "sales@open.com")
        for name in ("closed", "down"):
            self.assertIsNone(self.prospects[name].email)
            self.assertNotIn(f"https://{name}.com/", self.fetched)  # the page itself is never read
        reasons = {n: t for n, a, t in self.activity if a == "contact_skipped"}
        self.assertIn("disallows", reasons["closed"])
        self.assertIn("could not be read", reasons["down"])  # fail closed
        self.assertTrue(all(p.contact_checked_on for p in self.prospects.values()))  # not retried every hour

    def test_public_robots_helper(self):
        from reckon_sales_agent.research.politeness import robots_allow
        from reckon_sales_agent.research.url_safety import fetch  # the patched one

        self.assertTrue(robots_allow("https://open.com/contact", "Bot/1", {"timeout": 3}, fetcher=fetch))
        self.assertFalse(robots_allow("https://open.com/private/x", "Bot/1", {}, fetcher=fetch))
        self.assertFalse(robots_allow("https://closed.com/", "Bot/1", {}, fetcher=fetch))
        self.assertFalse(robots_allow("https://down.com/", "Bot/1", {}, fetcher=fetch))


if __name__ == "__main__":
    unittest.main()
