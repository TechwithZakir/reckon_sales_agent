from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvAgentStatus(Document):
    """Conv Agent Status. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        service.ensure_unique(self, ("user",), "This person already has an availability record.")
