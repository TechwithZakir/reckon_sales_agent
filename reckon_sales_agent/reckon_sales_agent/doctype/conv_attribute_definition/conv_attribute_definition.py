import re

import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvAttributeDefinition(Document):
    """Conv Attribute Definition. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        if not re.match(r"^[a-z][a-z0-9_]{0,31}$", self.key or ""):
            frappe.throw("The key can use lowercase letters, numbers and _ (start with a letter, up to 32).")
        if self.data_type == "List" and not (self.options or "").strip():
            frappe.throw("Add the choices, one per line.")
        service.ensure_unique(self, ("applies_to", "key"), "That key is already used.")
