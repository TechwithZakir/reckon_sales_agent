"""Jobs queued from a public request: the Company is found on the server, the job runs as the system, and the worker
refuses a Guest or a missing Company before it reads anything (the 2026-12-20 erpdev failures: "Guest users do not have a tenant context")."""
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent import job_guard  # noqa: E402


class FakeFrappe:
    def __init__(self, user="Guest"):
        self.session = SimpleNamespace(user=user)
        self.queued = []
        self.users_seen = []

    def set_user(self, user):
        self.session.user = user

    def enqueue(self, method, **kwargs):
        self.queued.append((method, self.session.user, kwargs))  # frappe captures the user at this moment


class PureRules(unittest.TestCase):
    def test_guest_is_queued_as_system_with_company(self):
        for guest in ("Guest", "guest", "", None):
            self.assertEqual(job_guard.queue_user(guest, "Acme"), "Administrator")

    def test_signed_in_user_is_kept(self):
        self.assertEqual(job_guard.queue_user("a@acme.test", "Acme"), "a@acme.test")

    def test_no_company_is_refused_plainly(self):
        for company in (None, "", "  "):
            with self.assertRaises(job_guard.JobRefused) as ctx:
                job_guard.queue_user("Guest", company)
            self.assertIn("company", str(ctx.exception))
            self.assertNotIn("Traceback", str(ctx.exception))

    def test_worker_refuses_guest_and_missing_company(self):
        with self.assertRaises(job_guard.JobRefused):
            job_guard.require_company_context("Acme", "Guest")
        with self.assertRaises(job_guard.JobRefused):
            job_guard.require_company_context("", "Administrator")
        self.assertEqual(job_guard.require_company_context("Acme", "Administrator"), "Acme")


class Queueing(unittest.TestCase):
    def test_guest_request_queues_as_system_and_restores_user(self):
        fr = FakeFrappe("Guest")
        job_guard.enqueue_for_company("m.job", "Acme", frappe=fr, queue="short", record="R1")
        method, user, kwargs = fr.queued[0]
        self.assertEqual((method, user), ("m.job", "Administrator"))
        self.assertEqual(kwargs["company"], "Acme")
        self.assertEqual(fr.session.user, "Guest")

    def test_guest_without_company_queues_nothing(self):
        fr = FakeFrappe("Guest")
        with self.assertRaises(job_guard.JobRefused):
            job_guard.enqueue_for_company("m.job", "", frappe=fr)
        self.assertEqual(fr.queued, [])
        self.assertEqual(fr.session.user, "Guest")

    def test_user_restored_when_enqueue_fails(self):
        fr = FakeFrappe("Guest")
        fr.enqueue = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("queue down"))
        with self.assertRaises(RuntimeError):
            job_guard.enqueue_for_company("m.job", "Acme", frappe=fr)
        self.assertEqual(fr.session.user, "Guest")


class WorkerNeverReadsForGuest(unittest.TestCase):
    def _frappe_with_reads(self, user):
        fr = ModuleType("frappe")
        fr.session = SimpleNamespace(user=user)
        fr.reads = []
        fr.logger = lambda name: SimpleNamespace(info=lambda *a: None)
        return fr

    def test_assistant_worker_refuses_guest_before_any_read(self):
        from reckon_sales_agent.conversations.assistant import usage

        fr = self._frappe_with_reads("Guest")
        with patch.object(usage, "_frappe", lambda: fr):
            self.assertIsNone(usage.run_for_message("Acme", "CONV-1", "MSG-1"))
        self.assertEqual(fr.reads, [])

    def test_assistant_worker_refuses_missing_company(self):
        from reckon_sales_agent.conversations.assistant import usage

        fr = self._frappe_with_reads("Administrator")
        with patch.object(usage, "_frappe", lambda: fr):
            self.assertIsNone(usage.run_for_message("", "CONV-1", "MSG-1"))

    def test_webhook_worker_refuses_guest_and_does_not_look_up_the_job(self):
        fr = ModuleType("frappe")
        fr.whitelist = lambda *a, **k: (lambda fn: fn)
        fr.session = SimpleNamespace(user="Guest")
        rl = ModuleType("frappe.rate_limiter")
        rl.rate_limit = lambda *a, **k: (lambda fn: fn)
        fr.rate_limiter = rl
        with patch.dict(sys.modules, {"frappe": fr, "frappe.rate_limiter": rl}):
            sys.modules.pop("reckon_sales_agent.api_v1_webhooks", None)
            import reckon_sales_agent.api_v1_webhooks as mod

            looked_up = []
            with patch.object(mod, "_find_company", lambda *a: looked_up.append(a) or "Acme"), \
                    patch.object(job_guard, "worker_guard", lambda c: job_guard.require_company_context(c, "Guest")):
                result = mod.process_event("media", "JOB-1", "done", "e1", "Acme")
            self.assertTrue(result.startswith("refused:"))
            self.assertEqual(looked_up, [])
        sys.modules.pop("reckon_sales_agent.api_v1_webhooks", None)


if __name__ == "__main__":
    unittest.main()
