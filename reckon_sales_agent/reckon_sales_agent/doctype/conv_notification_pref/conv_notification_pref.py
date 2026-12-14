from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvNotificationPref(Document):
    """Conv Notification Pref. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        service.ensure_unique(self, ("user",), "This person already has notification settings.")
