"""The finish alert delivery (Frappe side) with a stubbed Frappe: who is told, the Company switches, no double alert, and
tenant isolation (the Company comes from the job record; another Company's users never receive it)."""
import importlib
import json
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace

from reckon_sales_agent.media import runlog as rl


class AttrDict(dict):
    """Like ``frappe._dict``: reads as a dict and as attributes."""
    __getattr__ = dict.get


class World:
    def __init__(self):
        self.mail, self.bell, self.activity, self.enqueued = [], [], [], []
        self.users = {"req@acme": ("req@acme.test", 1), "boss@acme": ("boss@acme.test", 1), "spy@beta": ("spy@beta.test", 1)}
        self.jobs = {"J1": {"name": "J1", "company": "acme", "status": "needs_review", "requested_by": "req@acme", "brief": "Spring sale banner",
                            "asset_type": "image", "error_message": "", "error_code": ""}}
        self.settings = {"media_alert_enabled": 1, "media_alert_to_requester": 1, "media_alert_recipients": ""}
        self.allowed = {"req@acme": "acme", "boss@acme": "acme", "spy@beta": "beta"}


@contextmanager
def stubbed(world):
    names = ("frappe", "frappe.utils", "reckon_sales_agent.usage", "reckon_sales_agent.media.frappe_ports",
             "reckon_sales_agent.crm_tenancy", "reckon_sales_agent.media.runlog_frappe", "reckon_sales_agent.media.run_alerts")
    saved = {n: sys.modules.get(n) for n in names}
    f = ModuleType("frappe")
    f.db = SimpleNamespace(
        get_value=lambda dt, name, fields=None, as_dict=False: AttrDict(world.jobs[name]) if name in world.jobs and as_dict
        else (world.users.get(name) if dt == "User" else None),
        exists=lambda dt, what=None: (what in world.users) if dt == "User" else bool(world.activity and what and any(
            all(a.get(k) == v for k, v in what.items()) for a in world.activity)) if isinstance(what, dict) else False,
        commit=lambda: None)
    f.sendmail = lambda **kw: world.mail.append(kw)
    f.get_doc = lambda d, name=None: SimpleNamespace(insert=lambda **k: world.bell.append(d), **(d if isinstance(d, dict) else {})) \
        if isinstance(d, dict) else SimpleNamespace(doctype=d, name=name)
    f.enqueue = lambda *a, **k: world.enqueued.append((a, k))
    fu = ModuleType("frappe.utils")
    fu.get_url = lambda path="": "https://erp.example" + path
    fu.get_datetime = lambda v: v
    f.utils = fu
    usage = ModuleType("reckon_sales_agent.usage")
    usage.get_settings = lambda company: SimpleNamespace(get=lambda k, d=None: world.settings.get(k, d))
    usage.log_activity = lambda company, action, ref, summary, **kw: world.activity.append(
        {"company": company, "action": action, "reference_doctype": ref.doctype, "reference_name": ref.name})
    ports = ModuleType("reckon_sales_agent.media.frappe_ports")

    class Checks:
        def user_can(self, company, user, action):
            return world.allowed.get(user) == company
    ports.FrappeMediaChecks = Checks
    tenancy = ModuleType("reckon_sales_agent.crm_tenancy")
    tenancy.get_tenant_company = lambda user: world.allowed.get(user)
    sys.modules.update({"frappe": f, "frappe.utils": fu, "reckon_sales_agent.usage": usage,
                        "reckon_sales_agent.media.frappe_ports": ports, "reckon_sales_agent.crm_tenancy": tenancy})
    for n in ("reckon_sales_agent.media.runlog_frappe", "reckon_sales_agent.media.run_alerts"):
        sys.modules.pop(n, None)
    try:
        mod = importlib.import_module("reckon_sales_agent.media.run_alerts")
        mod.FrappeRunStore = lambda: SimpleNamespace(steps=lambda *a: [
            rl.Step(rl.KIND_AI, "Plan", model="claude-sonnet-5-5", effort="medium", input_tokens=2000, output_tokens=300,
                    cost_usd=0.0105, started_at=10, ended_at=14),
            rl.Step(rl.KIND_IMAGE, "Drew", cost_usd=0.04, started_at=14, ended_at=20)])
        yield mod
    finally:
        for n, old in saved.items():
            if old is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = old


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def send(self, name="J1"):
        with stubbed(self.w) as mod:
            return mod.send_finish_alert("Media Generation Job", name)

    def test_the_requester_gets_a_bell_note_and_one_email_with_the_numbers_and_the_link(self):
        self.assertEqual(self.send(), "sent")
        self.assertEqual(len(self.w.bell), 1)
        (mail,) = self.w.mail
        self.assertEqual(mail["recipients"], ["req@acme.test"])
        self.assertTrue(mail["delayed"])                                   # the normal outbound queue, not a direct send
        self.assertIn("2,000 in, 300 out", mail["message"])
        self.assertIn("$0.0505", mail["subject"])
        self.assertIn("/desk/media-generation-job/J1", mail["message"])
        self.assertEqual((mail["reference_doctype"], mail["reference_name"]), ("Media Generation Job", "J1"))

    def test_the_company_can_switch_it_off(self):
        self.w.settings["media_alert_enabled"] = 0
        self.assertEqual(self.send(), "off")
        self.assertEqual((self.w.mail, self.w.bell), ([], []))

    def test_the_company_recipients_are_added_and_the_requester_can_be_left_out(self):
        self.w.settings.update(media_alert_to_requester=0, media_alert_recipients="boss@acme\nfinance@acme.test")
        self.assertEqual(self.send(), "sent")
        self.assertEqual(sorted(m["recipients"][0] for m in self.w.mail), ["boss@acme.test", "finance@acme.test"])

    def test_a_user_of_another_company_never_gets_this_companys_alert(self):
        self.w.settings["media_alert_recipients"] = "spy@beta"
        self.send()
        self.assertEqual([m["recipients"][0] for m in self.w.mail], ["req@acme.test"])

    def test_a_requester_who_may_no_longer_see_media_is_not_told(self):
        self.w.allowed.pop("req@acme")
        self.assertEqual(self.send(), "nobody")
        self.assertEqual(self.w.mail, [])

    def test_the_same_job_is_never_announced_twice(self):
        self.assertEqual(self.send(), "sent")
        self.assertEqual(self.send(), "skipped")
        self.assertEqual(len(self.w.mail), 1)

    def test_a_job_that_is_still_running_or_missing_sends_nothing(self):
        self.w.jobs["J1"]["status"] = "generating"
        self.assertEqual(self.send(), "skipped")
        self.assertEqual(self.send("nope" if False else "J1"), "skipped")
        with stubbed(self.w) as mod:
            self.assertEqual(mod.send_finish_alert("Some Other DocType", "J1"), "skipped")
        self.assertEqual(self.w.mail, [])

    def test_a_failed_job_says_why_and_a_paused_account_is_called_blocked(self):
        self.w.jobs["J1"].update(status="failed", error_message="AI is paused: the AI account has reached its usage limit. Ask your administrator.")
        self.assertEqual(self.send(), "sent")
        self.assertIn("blocked", self.w.mail[0]["subject"])
        self.assertIn("AI is paused", self.w.mail[0]["message"])

    def test_the_company_comes_from_the_record_so_the_caller_cannot_choose_it(self):
        import inspect
        with stubbed(self.w) as mod:
            self.assertEqual(list(inspect.signature(mod.send_finish_alert).parameters), ["run_doctype", "run_name"])
            mod.queue_alert("Media Generation Job", "J1")
        (args, kwargs), = self.w.enqueued
        self.assertNotIn("company", kwargs)
        self.assertTrue(kwargs["enqueue_after_commit"] and kwargs["deduplicate"])


class AskedColumnsTests(unittest.TestCase):
    def test_the_alert_asks_each_job_type_only_for_columns_it_has(self):
        doctypes = Path(__file__).parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"
        for doctype in ("Media Generation Job", "Video Generation Job"):
            folder = doctype.lower().replace(" ", "_")
            (path,) = doctypes.parent.parent.rglob(f"{folder}.json")
            meta = json.loads(path.read_text(encoding="utf-8"))
            have = {f["fieldname"] for f in meta["fields"]} | {"name"}
            asked = []
            with stubbed(World()) as mod:
                mod.frappe.db.get_value = lambda dt, name, fields=None, as_dict=False, got=asked: got.extend(fields)
                self.assertEqual(mod.send_finish_alert(doctype, "J1"), "skipped")
            self.assertEqual(sorted(set(asked) - have), [], doctype)


if __name__ == "__main__":
    unittest.main()
