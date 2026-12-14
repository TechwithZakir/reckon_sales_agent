import frappe
from frappe.model.document import Document


class ConvAssistantSettings(Document):
    """Conv Assistant Settings (CA4): one row per Company. Turning Auto reply on is for a Company admin only (the API also
    asks for a typed confirmation and writes the audit entry); business hours can never be relaxed."""

    def validate(self):
        from reckon_sales_agent.conversations import service

        service.ensure_unique(self, (), "This company already has assistant settings.")
        self.auto_reply_inside_business_hours_only = 1
        if self.auto_reply_min_citations is None or int(self.auto_reply_min_citations) < 1:
            self.auto_reply_min_citations = 1
        if (self.retrieval_floor or 0) < 0 or (self.retrieval_floor or 0) > 1:
            frappe.throw("The match floor is a number between 0 and 1.")
        if self.has_value_changed("auto_reply_enabled") and int(self.auto_reply_enabled or 0) \
                and not self.flags.ignore_permissions:
            from reckon_sales_agent.conversations import permissions

            permissions.assert_can(permissions.user_ctx(), "enable_auto_reply")
