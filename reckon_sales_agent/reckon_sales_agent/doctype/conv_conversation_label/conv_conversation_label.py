from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvConversationLabel(Document):
    """Conv Conversation Label. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        service.ensure_unique(self, ("conversation", "label"), "This label is already on the conversation.")
