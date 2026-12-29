"""Autopilot adds nothing to the CRM until a person approves, when the Company asks for that."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from reckon_sales_agent.agents.triage import triage_outcome
from reckon_sales_agent.autopilot import auto_approval_decision, waits_for_person

SETTINGS = {"auto_approve_enabled": 1, "auto_approve_min_fit": 50, "auto_approve_daily_cap": 10}
STRONG = {"review_status": "Pending", "qualification_status": "Qualified", "fit_score": 90, "evidence_confidence": 90}
ROOT = Path(__file__).resolve().parents[1] / "reckon_sales_agent"


class AskFirstTest(unittest.TestCase):
    def test_a_strong_lead_waits_for_a_person(self):
        self.assertEqual(auto_approval_decision(STRONG, {**SETTINGS, "crm_ask_first": 1}, 0),
                         (False, "Waiting for your approval."))
        self.assertTrue(auto_approval_decision(STRONG, {**SETTINGS, "crm_ask_first": 0}, 0)[0])

    def test_the_ai_may_set_aside_but_not_approve(self):
        self.assertEqual(triage_outcome("approve", 0.99, ask_first=True), "person")
        self.assertEqual(triage_outcome("reject", 0.99, ask_first=True), "reject")
        self.assertEqual(triage_outcome("approve", 0.99), "approve")

    def test_an_earlier_machine_approval_is_not_sent_to_the_crm(self):
        self.assertTrue(waits_for_person({"auto_approved": 1}, {"crm_ask_first": 1}))
        self.assertFalse(waits_for_person({"auto_approved": 0}, {"crm_ask_first": 1}))
        self.assertFalse(waits_for_person({"auto_approved": 1}, {"crm_ask_first": 0}))

    def test_asking_is_on_unless_the_company_turns_it_off(self):
        meta = json.loads((ROOT / "reckon_sales_agent" / "doctype" / "sales_agent_settings"
                           / "sales_agent_settings.json").read_text(encoding="utf-8"))
        field = next(f for f in meta["fields"] if f["fieldname"] == "crm_ask_first")
        self.assertEqual(field["default"], "1")
        self.assertIn("crm_ask_first", meta["field_order"])


if __name__ == "__main__":
    unittest.main()
