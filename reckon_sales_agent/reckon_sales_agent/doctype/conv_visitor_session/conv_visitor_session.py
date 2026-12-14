import frappe
from frappe import _
from frappe.model.document import Document


class ConvVisitorSession(Document):
    """One visitor's chat session on a website. Only the widget service writes these; the page address is stored without
    its query string, and the visitor's network address is stored only as a daily-salted hash."""

    def validate(self):
        if self.page_url_first and "?" in self.page_url_first:
            self.page_url_first = self.page_url_first.split("?", 1)[0][:500]
        if not self.is_new() and frappe.session.user != "Administrator" and self.has_value_changed("session_id"):
            frappe.throw(_("A chat session id cannot be changed."), frappe.ValidationError)
