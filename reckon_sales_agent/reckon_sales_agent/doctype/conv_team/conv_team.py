import frappe
from frappe.model.document import Document

from reckon_sales_agent.conversations import service, teams


class ConvTeam(Document):
    """Conv Team. Rules: docs/conversation-agent/design.md 4.2 (CA1)."""

    def validate(self):
        self.title = " ".join((self.title or "").split())
        if not self.title:
            frappe.throw("Give the team a name.")
        teams._members(self.company, [m.user for m in self.members])  # everyone must belong to this Company
        service.ensure_unique(self, ("title",), "That team name is already used.")
