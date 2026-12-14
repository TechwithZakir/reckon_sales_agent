import json

import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import rules


class ConvMacro(Document):
    """Conv Macro. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        for row in self.actions:
            row.params_json = json.dumps(rules.validate_action(row.action, json.loads(row.params_json or "{}")), sort_keys=True)
        if not self.actions:
            frappe.throw("Add at least one action.")
