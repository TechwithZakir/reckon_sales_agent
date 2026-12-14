"""launch_campaign and send_approved_message go through policy.decide and the approval fingerprint (design 4.1, 15.2)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from runtime_fakes import Harness  # noqa: E402

from reckon_sales_agent.contracts import SalesAgentError  # noqa: E402
from reckon_sales_agent.runtime import bindings, nodes  # noqa: E402

LAUNCH = {"action": "launch_campaign", "input_data": {"campaign": "C1"}}
SEND = {"action": "send_approved_message", "input_data": {"campaign": "C1", "limit": 5}}


class Env:
    """A campaign whose content can change between the pause and the resume."""

    def __init__(self):
        self.content = "v1"
        self.launched, self.sent, self.approvers = 0, 0, []

    def bind(self, task, tenant):
        return {"content": self.content}

    def runners(self):
        def launch(inp):
            self.launched += 1
            self.approvers.append(nodes.APPROVER.get())
            return {"output": {"launched": True}}

        def send(inp):
            self.sent += 1
            return {"output": {"sent": 3}}
        return {"launch_campaign": launch, "send_approved_message": send}


def harness(env):
    return Harness(runners=env.runners(), bind=env.bind)


def approve(h, eid, user="boss@acme.test"):
    fp = h.service.get("Acme", user, eid)["approval_fingerprint"]
    return h.service.resume("Acme", user, eid, approve=True, fingerprint=fp)


class ApprovalWiringTests(unittest.TestCase):
    def test_launch_stops_for_approval_and_does_not_run(self):
        env = Env()
        h = harness(env)
        out = h.create([LAUNCH])
        self.assertTrue(out["approval_required"])
        self.assertEqual(h.service.execute(out["execution_id"]), "waiting_approval")
        self.assertEqual(env.launched, 0)

    def test_it_resumes_only_on_a_matching_approval_and_records_who_approved(self):
        env = Env()
        h = harness(env)
        eid = h.create([LAUNCH])["execution_id"]
        h.service.execute(eid)
        approve(h, eid)
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual((env.launched, env.approvers), (1, ["boss@acme.test"]))

    def test_a_wrong_fingerprint_cannot_resume(self):
        env = Env()
        h = harness(env)
        eid = h.create([LAUNCH])["execution_id"]
        h.service.execute(eid)
        with self.assertRaises(SalesAgentError):
            h.service.resume("Acme", "boss@acme.test", eid, approve=True, fingerprint="0" * 64)
        self.assertEqual(env.launched, 0)

    def test_changing_the_campaign_after_approval_voids_it(self):
        env = Env()
        h = harness(env)
        eid = h.create([LAUNCH])["execution_id"]
        h.service.execute(eid)
        approve(h, eid)
        env.content = "v2"  # someone edited the campaign between approval and the worker run
        self.assertEqual(h.service.execute(eid), "failed")
        self.assertEqual(env.launched, 0)
        self.assertIn("approval", h.repo.get(eid)["error_summary"].lower())

    def test_a_rejection_runs_nothing(self):
        env = Env()
        h = harness(env)
        eid = h.create([SEND])["execution_id"]
        h.service.execute(eid)
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        h.service.resume("Acme", "boss@acme.test", eid, approve=False, fingerprint=fp)
        h.service.execute(eid)
        self.assertEqual(env.sent, 0)
        self.assertEqual(h.repo.get(eid)["status"], "cancelled")

    def test_send_never_goes_out_without_approval_even_if_the_caller_says_no_review(self):
        env = Env()
        h = harness(env)
        eid = h.create([{**SEND, "requires_review": False}])["execution_id"]
        self.assertEqual(h.service.execute(eid), "waiting_approval")
        self.assertEqual(env.sent, 0)

    def test_the_kill_switch_stops_a_send_even_after_approval(self):
        env = Env()
        h = harness(env)
        eid = h.create([SEND])["execution_id"]
        h.service.execute(eid)
        approve(h, eid)
        h.checks.kill = True
        self.assertEqual(h.service.execute(eid), "failed")
        self.assertEqual(env.sent, 0)

    def test_approving_launch_does_not_approve_the_send(self):
        env = Env()
        h = harness(env)
        eid = h.create([LAUNCH, SEND])["execution_id"]
        h.service.execute(eid)
        approve(h, eid)
        self.assertEqual(h.service.execute(eid), "waiting_approval")  # the send needs its own approval
        self.assertEqual((env.launched, env.sent), (1, 0))
        approve(h, eid)
        self.assertEqual(h.service.execute(eid), "completed")
        self.assertEqual(env.sent, 1)

    def test_a_user_without_approver_rights_cannot_approve(self):
        env = Env()
        h = harness(env)
        eid = h.create([LAUNCH])["execution_id"]
        h.service.execute(eid)
        fp = h.service.get("Acme", "boss@acme.test", eid)["approval_fingerprint"]
        h.checks.denied.add(("intern@acme.test", "approve"))
        with self.assertRaises(SalesAgentError):
            h.service.resume("Acme", "intern@acme.test", eid, approve=True, fingerprint=fp)

    def test_the_policy_matrix_still_says_a_person_decides(self):
        from reckon_sales_agent.agents import policy

        self.assertEqual(policy.decide("launch_campaign").outcome, policy.NEEDS_APPROVAL)
        self.assertEqual(policy.decide("send_approved_message").outcome, policy.NEEDS_APPROVAL)
        self.assertTrue(nodes.ACTIONS["launch_campaign"].customer_facing and nodes.ACTIONS["send_approved_message"].customer_facing)


class BindingTests(unittest.TestCase):
    CAMPAIGN = {"offer": "Demo", "steps": [{"step_no": 1, "channel": "Email", "subject_template": "Hi",
                                            "body_template": "Hello"}]}

    def test_other_actions_have_no_binding(self):
        self.assertEqual(bindings.compute("generate_draft", self.CAMPAIGN), {})

    def test_campaign_content_changes_the_binding(self):
        a = bindings.compute("launch_campaign", self.CAMPAIGN)
        changed = {**self.CAMPAIGN, "steps": [{**self.CAMPAIGN["steps"][0], "body_template": "Buy now!"}]}
        self.assertNotEqual(a, bindings.compute("launch_campaign", changed))

    def test_the_exact_messages_are_bound_for_sending(self):
        base = bindings.compute("send_approved_message", self.CAMPAIGN, [{"name": "M1", "approval_fingerprint": "a"}])
        more = bindings.compute("send_approved_message", self.CAMPAIGN, [{"name": "M1", "approval_fingerprint": "a"},
                                                                         {"name": "M2", "approval_fingerprint": "b"}])
        edited = bindings.compute("send_approved_message", self.CAMPAIGN, [{"name": "M1", "approval_fingerprint": "z"}])
        self.assertNotEqual(base, more)
        self.assertNotEqual(base, edited)

    def test_the_order_of_messages_does_not_matter(self):
        one = [{"name": "M1", "approval_fingerprint": "a"}, {"name": "M2", "approval_fingerprint": "b"}]
        self.assertEqual(bindings.compute("send_approved_message", self.CAMPAIGN, one),
                         bindings.compute("send_approved_message", self.CAMPAIGN, one[::-1]))


class WhatsAppPathTests(unittest.TestCase):
    """Design 4.5: sending external messages needs policy and approval. WhatsApp, SMS and email share one sender."""
    APP = Path(__file__).parents[1] / "reckon_sales_agent"

    def test_only_the_campaign_engine_calls_the_channel_sender(self):
        importers = []
        for path in self.APP.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "providers.channels import" in text and any(
                    part.strip() == "send" or part.strip().startswith("send,")
                    for line in text.splitlines() if "providers.channels import" in line
                    for part in line.split("import", 1)[1].replace("(", "").split(",")):
                importers.append(path.relative_to(self.APP).as_posix())
        self.assertEqual(importers, ["campaigns/engine.py"])

    def test_send_message_asks_policy_before_every_customer_send(self):
        source = (self.APP / "campaigns" / "engine.py").read_text(encoding="utf-8")
        body = source[source.index("def send_message"):source.index("def _instrument")]
        for needle in ('decide("send_approved_message"', "settings.kill_switch", "is_suppressed(", "reachability(",
                       "within_service_window", "approval_current(campaign.approval_fingerprint"):
            self.assertIn(needle, body)
        self.assertLess(body.index('decide("send_approved_message"'), body.index("send(channel, message, settings)",
                                                                                 body.index("reserve(")))

    def test_the_agents_reply_path_ends_in_the_same_sender(self):
        source = (self.APP / "agents" / "engagement_agent.py").read_text(encoding="utf-8")
        self.assertIn('decide("answer_routine_question"', source)
        self.assertIn("send_message(reply)", source)


if __name__ == "__main__":
    unittest.main()
