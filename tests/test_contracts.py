import unittest

from pydantic import ValidationError

from reckon_sales_agent.contracts import (
    AgentExecutionInput,
    AgentExecutionResult,
    ModelSpec,
    ProviderCapability,
    StorageUploadFailed,
    UsageRecord,
)
from reckon_sales_agent.contracts.errors import RETRYABLE, BudgetExceeded


class ContractsTest(unittest.TestCase):
    def test_input_requires_tenant_and_trace(self):
        with self.assertRaises(ValidationError):
            AgentExecutionInput(user_id="u", execution_id="e", task_id="t", objective="o")
        ok = AgentExecutionInput(tenant_id="Acme", user_id="u", execution_id="e", task_id="t", objective="o", trace_id="x")
        self.assertTrue(ok.approval_required)

    def test_result_status_is_closed_set(self):
        with self.assertRaises(ValidationError):
            AgentExecutionResult(task_id="t", status="done", trace_id="x")

    def test_usage_category_is_closed_set(self):
        with self.assertRaises(ValidationError):
            UsageRecord(tenant_id="a", provider="p", model="m", category="bogus", quantity=1, unit="u")

    def test_model_spec_and_errors(self):
        spec = ModelSpec(provider="p", model="m", display_name="M", capabilities=[ProviderCapability.IMAGE])
        self.assertEqual(spec.capabilities[0].value, "image")
        self.assertIn(StorageUploadFailed, RETRYABLE)
        self.assertNotIn(BudgetExceeded, RETRYABLE)
        self.assertEqual(BudgetExceeded("no budget", "detail").code, "budget_exceeded")


if __name__ == "__main__":
    unittest.main()
