import json

import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvSavedView(Document):
    """Conv Saved View. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        try:
            service.validate_filters(json.loads(self.filters_json or "{}"))
        except ValueError:
            frappe.throw("The saved filter is not valid.")
