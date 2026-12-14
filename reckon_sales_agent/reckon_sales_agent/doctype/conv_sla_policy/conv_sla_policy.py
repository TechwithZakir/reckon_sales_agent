import frappe
from frappe.model.document import Document


class ConvSLAPolicy(Document):
    """Conv SLA Policy. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        if not (self.first_response_minutes or self.resolution_minutes):
            frappe.throw("Set a first reply time, a resolution time, or both.")
        if not 1 <= int(self.at_risk_percent or 80) <= 99:
            frappe.throw("'At risk' must be between 1 and 99 percent.")
