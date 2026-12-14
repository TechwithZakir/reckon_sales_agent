import json

from frappe.model.document import Document

from reckon_sales_agent.conversations import rules


class ConvAction(Document):
    """Conv Action. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        self.params_json = json.dumps(rules.validate_action(self.action, json.loads(self.params_json or "{}")), sort_keys=True)
