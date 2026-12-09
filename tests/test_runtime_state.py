"""Graph state: ids and summaries only (RSA-202)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.runtime import state as st  # noqa: E402
from reckon_sales_agent.runtime.nodes import validate_plan  # noqa: E402


def make(**over):
    base = dict(tenant_id="Acme", user_id="a@acme.test", execution_id="E1", objective="Go", trace_id="t1",
                plan=validate_plan([{"action": "analyze_campaign"}]))
    base.update(over)
    return st.initial_state(**base)


class StateTests(unittest.TestCase):
    def test_initial_state_has_the_contract_fields(self):
        state = make()
        for key in ("tenant_id", "user_id", "execution_id", "campaign_id", "objective", "plan", "active_agent",
                    "agent_results", "evidence", "approval_status", "budget_limit", "estimated_cost", "actual_cost",
                    "iteration_count", "execution_status", "error", "trace_id"):
            self.assertIn(key, state)
        self.assertEqual(state["execution_status"], "queued")

    def test_required_ids_cannot_be_missing(self):
        for key in ("tenant_id", "user_id", "execution_id", "trace_id"):
            with self.assertRaises(st.StateError):
                make(**{key: ""})

    def test_credentials_and_bulk_data_are_rejected(self):
        state = make()
        for bad in ({"api_key": "x"}, {"nested": {"access_token": "x"}}, {"u": "https://d/x?X-Goog-Signature=abc"},
                    {"blob": b"bytes"}, {"text": "x" * 5000}, {"auth": "Bearer abcdefghijklmnopqrstuvwxyz"}):
            with self.assertRaises(st.StateError, msg=str(bad)):
                st.validate_state({**state, "evidence": [bad]})

    def test_state_round_trips_through_json(self):
        import json
        state = make()
        self.assertEqual(json.loads(json.dumps(state)), state)
        st.validate_state(json.loads(json.dumps(state)))

    def test_unknown_status_and_version_are_rejected(self):
        with self.assertRaises(st.StateError):
            st.validate_state({**make(), "execution_status": "weird"})
        with self.assertRaises(st.StateError):
            st.validate_state({**make(), "state_version": 99})

    def test_state_of_another_company_is_refused(self):
        with self.assertRaises(st.StateError):
            st.assert_same_tenant(make(), "Other")

    def test_terminal_statuses_never_restart(self):
        for status in st.TERMINAL:
            self.assertFalse(st.can_move(status, st.RUNNING))
        self.assertTrue(st.can_move(st.RUNNING, st.WAITING_APPROVAL))
        self.assertTrue(st.can_move(st.RUNNING, st.QUEUED))  # recovery

    def test_plan_rejects_secrets_unknown_actions_and_bad_inputs(self):
        for tasks in ([], [{"action": "delete_everything"}], [{"action": "analyze_campaign", "input_data": {"api_key": "k"}}],
                      [{"action": "analyze_campaign", "input_data": {"days": 9999}}],
                      [{"action": "research_company"}], [{"action": "analyze_campaign"}] * 21):
            with self.assertRaises(ValueError, msg=str(tasks)):
                validate_plan(tasks)


if __name__ == "__main__":
    unittest.main()
