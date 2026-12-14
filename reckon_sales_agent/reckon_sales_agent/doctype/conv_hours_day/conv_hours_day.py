import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import hours


class ConvHoursDay(Document):
    """Conv Hours Day. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        start, end = hours._minute(self.open_time), hours._minute(self.close_time, 1440)
        if not self.closed and not 0 <= start < end <= 1440:
            frappe.throw("The closing time must be after the opening time.")
