import re

import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import canned, service


class ConvCannedResponse(Document):
    """Conv Canned Response. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        self.short_code = (self.short_code or "").strip().lower()
        if not re.match(r"^[a-z0-9_-]{1,32}$", self.short_code):
            frappe.throw("The short code can use lowercase letters, numbers, - and _ (up to 32).")
        for found in canned._VAR.findall(self.body_text or ""):
            if found not in canned.VARIABLES:
                frappe.throw("Only these placeholders can be used: " + ", ".join("{{" + v + "}}" for v in canned.VARIABLES))
        if self.scope == "Personal" and not self.owner_user:
            self.owner_user = frappe.session.user
        service.ensure_unique(self, ("short_code", "owner_user"), "That short code is already used.")
