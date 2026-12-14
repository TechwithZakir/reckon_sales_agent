import frappe
from frappe.model.document import Document


class ConvAuditEvent(Document):
    """Conv Audit Event. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        if not self.is_new():
            frappe.throw("The audit trail cannot be changed.", frappe.PermissionError)

    def on_trash(self):
        if frappe.session.user != "Administrator" and "System Manager" not in frappe.get_roles():
            frappe.throw("The audit trail cannot be deleted.", frappe.PermissionError)
