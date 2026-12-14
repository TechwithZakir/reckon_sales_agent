from zoneinfo import ZoneInfo

import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import service


class ConvBusinessHours(Document):
    """Conv Business Hours. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        try:
            ZoneInfo(self.time_zone or "")
        except Exception:
            frappe.throw("Choose a time zone from the list, for example Asia/Dhaka.")
        service.ensure_unique(self, ("title",), "That schedule name is already used.")
