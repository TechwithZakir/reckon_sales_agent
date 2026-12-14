import json

import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import rules


class ConvRule(Document):
    """Conv Rule. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        rules.validate_conditions(self.match_mode or "All", [(c.field, c.operator, c.value or "") for c in self.conditions])
        for row in self.actions:
            row.params_json = json.dumps(rules.validate_action(row.action, json.loads(row.params_json or "{}")), sort_keys=True)
        if not self.actions:
            frappe.throw("Add at least one action.")
