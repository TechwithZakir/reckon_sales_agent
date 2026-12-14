from frappe.model.document import Document

from reckon_sales_agent.conversations import labels, service


class ConvLabel(Document):
    """Conv Label. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        values = labels.clean(self.as_dict())
        self.update(values)
        service.ensure_unique(self, ("title",), "That label name is already used.")
