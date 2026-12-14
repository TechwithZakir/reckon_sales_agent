from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvContactProfile(Document):
    """Conv Contact Profile. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        service.ensure_unique(self, ("prospect",), "This contact already has a profile.")
