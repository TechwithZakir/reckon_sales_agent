import frappe
from frappe.model.document import Document


class ConvCSAT(Document):
    """Conv CSAT. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        if self.rating and not 1 <= int(self.rating) <= 5:
            frappe.throw("The rating must be from 1 to 5.")
        self.comment = (self.comment or "")[:1000] or None
