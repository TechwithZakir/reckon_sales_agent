from frappe.model.document import Document

from reckon_sales_agent.conversations import rules


class ConvCondition(Document):
    """Conv Condition. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        rules.validate_conditions("All", [(self.field, self.operator, self.value or "")])
