import frappe
from frappe.model.document import Document


class ConvContactNote(Document):
    """Conv Contact Note. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        self.note = (self.note or "").strip()[:3000]
        if not self.note:
            frappe.throw("Write the note first.")
        if not self.author:
            self.author = frappe.session.user
