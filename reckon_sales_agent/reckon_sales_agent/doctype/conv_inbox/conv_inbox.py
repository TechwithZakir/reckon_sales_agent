import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvInbox(Document):
    """Conv Inbox. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        if int(self.reopen_window_hours or 72) < 0 or int(self.max_open_per_agent or 0) < 0:
            frappe.throw("Hours and limits cannot be negative.")
        members = [m.user for m in self.members]
        if members:
            belongs = set(frappe.get_all("Tenant User Assignment", filters={
                "company": self.company, "active": 1, "user": ["in", members]}, pluck="user"))
            if set(members) - belongs:
                frappe.throw("Everyone with access to an inbox must be part of this Company.")
        before = self.get_doc_before_save()
        if self.assistant_mode == "Auto reply" and (not before or before.assistant_mode != "Auto reply"):
            from reckon_sales_agent.constants import ADMIN_ROLE, VENDOR_ROLES

            if not ({ADMIN_ROLE, *VENDOR_ROLES} & set(frappe.get_roles())):
                frappe.throw("Only a Company admin can turn on automatic replies.", frappe.PermissionError)
        service.ensure_unique(self, ("title",), "An inbox with that name already exists.")
