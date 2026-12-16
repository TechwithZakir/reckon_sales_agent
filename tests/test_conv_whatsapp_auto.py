"""Automatic replies on WhatsApp (WA4): every gate, with fake ports and a fake model. Nothing is sent, nothing is deployed."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from conv_assistant_fakes import FakePorts

from reckon_sales_agent.conversations.assistant import graph
from reckon_sales_agent.conversations.assistant import usage as U
from reckon_sales_agent.conversations.assistant.whatsapp import (
    InboxConfig,
    WhatsAppFacts,
    apply_whatsapp_policy,
    dump_config,
    parse_config,
    reply_mode,
)
from reckon_sales_agent.conversations.types import SendDecision

Q = "How long does delivery take in Dhaka?"
ROOT = Path(__file__).parents[1] / "reckon_sales_agent"


def wa(**kw):
    """WhatsApp facts: the owner switched everything on, an existing contact, window open, no recent replies."""
    config = kw.pop("config", InboxConfig(auto=True, trust_new=False, dry_run=False))
    return WhatsAppFacts(config=config, **{"is_new_contact": False, "window_open": True, **kw})


def run(question=Q, facts=None, settings=None, **kw):
    kw.setdefault("inbox_mode", "Auto reply")
    kw.setdefault("channel", "WhatsApp")
    ports = FakePorts(question=question, settings={"auto_reply_enabled": 1, **(settings or {})},
                      whatsapp=facts or wa(), channel_allows_auto=True, **kw)
    return graph.run_answer("Acme", "C1", "M1", "t", ports), ports


class OwnerSwitch(unittest.TestCase):
    def test_everything_is_off_by_default(self):
        for raw in (None, "", "not json", "{}", json.dumps({"OTHER": {"auto": 1}})):
            cfg = parse_config(raw, "INBOX")
            self.assertEqual((cfg.auto, cfg.trust_new, cfg.dry_run), (False, False, True), raw)

    def test_a_reply_waits_when_the_owner_did_not_switch_the_inbox_on(self):
        a, ports = run(facts=wa(config=InboxConfig()))
        self.assertEqual(a.decision.outcome, "block")
        self.assertIn("whatsapp_auto_off", a.decision.reasons)
        self.assertEqual((a.text, a.answer_id), ("", ""))
        self.assertEqual(ports.recorded, [])

    def test_switches_are_stored_per_inbox(self):
        raw = dump_config(None, "A", InboxConfig(True, False, False))
        raw = dump_config(raw, "B", InboxConfig(True, True, True))
        self.assertEqual(parse_config(raw, "A"), InboxConfig(True, False, False))
        self.assertEqual(parse_config(raw, "B"), InboxConfig(True, True, True))
        self.assertEqual(parse_config(raw, "C"), InboxConfig())

    def test_only_the_owner_can_switch_it_on(self):
        code = (ROOT / "conversations" / "assistant" / "admin.py").read_text(encoding="utf-8")
        body = code.split("def set_whatsapp_inbox")[1].split("\n\n\n")[0]
        self.assertIn('assert_can(ctx, "enable_auto_reply")', body)
        self.assertIn('row["company"] != company', body)
        mode = code.split("def set_inbox_mode")[1].split("\n\n\n")[0]
        self.assertIn("WhatsApp switches", mode)  # the plain mode list cannot turn WhatsApp auto reply on


class SwitchOffMeansSilent(unittest.TestCase):
    """A WhatsApp conversation set to "Company default" with the inbox switch OFF never gets an answer or a draft."""

    def test_no_reply_and_no_draft_in_any_inbox_mode_until_the_owner_switches_it_on(self):
        off = wa(config=InboxConfig(auto=False, trust_new=True, dry_run=False))
        for mode in ("Auto reply", "Draft for approval"):
            for question in (Q, "I want a refund"):      # an answerable question and one for a person: both stay silent
                a, ports = run(question, facts=off, inbox_mode=mode, conversation_ai_mode="Company default")
                self.assertEqual(a.decision.outcome, "block", (mode, question))
                self.assertEqual((a.text, a.answer_id, a.citations), ("", "", ()))
                self.assertEqual(ports.recorded, [])      # nothing recorded, so no draft and no hand-over side effects
                self.assertEqual(ports.searched, [])      # and no AI cost
        on = wa(config=InboxConfig(auto=True, trust_new=False, dry_run=False))
        a, ports = run(facts=on, conversation_ai_mode="Company default")
        self.assertEqual(a.decision.outcome, "auto")
        self.assertTrue(a.text)

    def test_the_exact_setting_names(self):
        code = (ROOT / "conversations" / "assistant" / "admin.py").read_text(encoding="utf-8")
        self.assertIn("whatsapp_json", code)
        self.assertEqual(InboxConfig.__dataclass_fields__.keys(), {"auto", "trust_new", "dry_run"})


class Answering(unittest.TestCase):
    def test_all_gates_open_sends_and_records_it(self):
        a, ports = run()
        self.assertEqual(a.decision.outcome, "auto")
        self.assertTrue(a.citations)       # answered from the approved sources, and names them
        self.assertEqual(ports.recorded[-1]["decision"], "Sent")

    def test_topics_for_people_are_handed_over_without_text(self):
        for question in ("I want a refund", "I want to talk to a person", "my password is lost", "this is a scam, I will sue"):
            a, _ = run(question)
            self.assertEqual(a.decision.outcome, "handoff", question)
            self.assertEqual(a.text, "")

    def test_an_unanswerable_question_is_handed_over_not_guessed(self):
        a, _ = run("Do you sell submarines made of cheese?")
        self.assertEqual(a.decision.outcome, "handoff")
        self.assertEqual(a.text, "")

    def test_price_questions_never_go_out_unseen(self):
        a, _ = run("How much does delivery cost?")
        self.assertNotEqual(a.decision.outcome, "auto")


class ReplyWindow(unittest.TestCase):
    def test_outside_24_hours_a_person_takes_over_and_nothing_is_sent(self):
        a, ports = run(facts=wa(window_open=False))
        self.assertEqual(a.decision.outcome, "handoff")
        self.assertEqual(a.handoff_reason, "window_closed")
        self.assertEqual(a.text, "")       # no free text and no template text for the customer
        self.assertNotEqual(ports.recorded[-1]["decision"], "Sent")

    def test_the_team_note_explains_it_in_plain_words(self):
        from reckon_sales_agent.conversations.assistant.policy import reason_text

        self.assertIn("24 hours", reason_text("window_closed"))
        self.assertIn("template", reason_text("window_closed"))

    def test_the_assistant_code_never_sends_a_template(self):
        for name in ("whatsapp.py", "usage.py", "graph.py"):
            code = (ROOT / "conversations" / "assistant" / name).read_text(encoding="utf-8")
            self.assertNotIn("send_template", code, name)


class OptOutAndTestMode(unittest.TestCase):
    def test_a_contact_who_asked_us_to_stop_gets_nothing(self):
        for flag in ({"suppressed": True}, {"consent_withdrawn": True}, {"contact_blocked": True}):
            a, ports = run(**flag)
            self.assertEqual(a.decision.outcome, "block", flag)
            self.assertEqual(a.text, "")
            self.assertNotEqual(ports.recorded[-1]["decision"], "Sent")

    def test_test_mode_writes_the_reply_but_never_sends_it(self):
        a, ports = run(facts=wa(config=InboxConfig(auto=True, trust_new=True, dry_run=True)))
        self.assertEqual(a.decision.outcome, "draft")
        self.assertIn("dry_run", a.decision.reasons)
        self.assertTrue(a.text)
        self.assertNotEqual(ports.recorded[-1]["decision"], "Sent")

    def test_the_audit_says_which_it_was(self):
        self.assertEqual(reply_mode("Queued", SendDecision("auto", ("all_conditions_met",))), "sent")
        self.assertEqual(reply_mode("Pending approval", SendDecision("draft", ("dry_run",))), "dry_run")
        self.assertEqual(reply_mode("Pending approval", SendDecision("draft", ("new_contact",))), "waiting_for_approval")


class NewContacts(unittest.TestCase):
    def test_the_first_reply_to_a_new_contact_waits_for_approval(self):
        a, _ = run(facts=wa(is_new_contact=True))
        self.assertEqual(a.decision.outcome, "draft")
        self.assertIn("new_contact", a.decision.reasons)

    def test_trusting_new_contacts_lets_it_go(self):
        a, _ = run(facts=wa(is_new_contact=True, config=InboxConfig(auto=True, trust_new=True, dry_run=False)))
        self.assertEqual(a.decision.outcome, "auto")


class Limits(unittest.TestCase):
    def test_the_hourly_limits_hand_over(self):
        for kw in ({"auto_last_hour_conversation": 3}, {"auto_last_hour_company": 100}):
            a, _ = run(facts=wa(**kw))
            self.assertEqual(a.decision.outcome, "handoff", kw)
            self.assertEqual(a.handoff_reason, "rate_limited")
        a, _ = run(facts=wa(auto_last_hour_conversation=2, auto_last_hour_company=99))
        self.assertEqual(a.decision.outcome, "auto")

    def test_the_company_budget_and_turn_cap_still_apply(self):
        a, _ = run(settings={"max_ai_turns_per_conversation": 2}, ai_turns_used=2)
        self.assertEqual(a.handoff_reason, "turn_cap")

    def test_the_company_switch_off_keeps_it_a_draft(self):
        a, _ = run(settings={"auto_reply_enabled": 0})
        self.assertEqual(a.decision.outcome, "draft")

    def test_working_hours_still_apply(self):
        a, _ = run(inside_business_hours=False)
        self.assertEqual(a.decision.outcome, "draft")


class OverlayOnlyTightens(unittest.TestCase):
    def test_it_never_turns_a_refusal_into_a_send(self):
        for outcome in ("draft", "handoff", "block"):
            d = SendDecision(outcome, ("x",))
            self.assertEqual(apply_whatsapp_policy(d, wa()), d)

    def test_every_gate_on_a_fixed_text_too(self):
        # the hand-over and away texts use the same overlay in usage.send_static
        code = (ROOT / "conversations" / "assistant" / "usage.py").read_text(encoding="utf-8")
        self.assertIn("apply_whatsapp_policy(decision, ports.ctx.whatsapp)", code)


class AuditAndWorker(unittest.TestCase):
    def test_every_whatsapp_reply_writes_an_audit_entry_with_ids_only(self):
        entries = []
        ports = SimpleNamespace(last_passages=[SimpleNamespace(ref_doctype="Help Article", ref_name="A1"),
                                               SimpleNamespace(ref_doctype="Help Article", ref_name="A1")])
        answer = SimpleNamespace(answer_id="ANS-1")
        import reckon_sales_agent.conversations.service as service

        original, service.audit = service.audit, lambda *a, **k: entries.append(a)
        try:
            U.audit_whatsapp_reply("Acme", "C1", answer, SendDecision("draft", ("dry_run",)), "Pending approval", ports)
        finally:
            service.audit = original
        company, conversation, event, actor, actor_type, detail = entries[0]
        self.assertEqual((company, event, actor_type), ("Acme", "assistant_whatsapp_reply", "Assistant"))
        self.assertEqual(detail["mode"], "dry_run")
        self.assertEqual(detail["sources"], ["Help Article:A1"])
        self.assertNotIn("text", detail)

    def test_the_worker_reads_the_gates_fresh_and_rechecks_the_company(self):
        code = (ROOT / "conversations" / "assistant" / "frappe_ports.py").read_text(encoding="utf-8")
        facts = code.split("def _whatsapp_facts")[1].split("def _history")[0]
        for needle in ("parse_config(settings.get", "_window(", "Sales Chat Message", "Conv AI Answer", "self.company"):
            self.assertIn(needle, facts)
        run_code = (ROOT / "conversations" / "assistant" / "usage.py").read_text(encoding="utf-8").split("def run_for_message")[1]
        self.assertIn("usage.assert_entitled(company)", run_code)
        self.assertIn("service.own(company", run_code)

    def test_a_whatsapp_phone_is_verified_only_through_the_existing_rule(self):
        from reckon_sales_agent.conversations.assistant import data_guard

        self.assertIn("WhatsApp", data_guard.VERIFIED_CHANNELS)
        code = (ROOT / "conversations" / "assistant" / "whatsapp.py").read_text(encoding="utf-8")
        self.assertNotIn("verified", code.lower().replace("never", ""))   # this module adds no identity rule of its own


if __name__ == "__main__":
    unittest.main()
