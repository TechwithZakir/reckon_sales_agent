"""One Canva connection per Company (``unique`` on company is correct only here). Holds encrypted tokens (permlevel 1).

Tenant users never edit this record: ``media/canva`` writes it as the system after resolving the Company on the server.
Tokens are never returned by any API.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.tenant import current_company, is_system_actor


class CanvaConnection(Document):
    def before_validate(self):
        if not self.company and not is_system_actor():
            self.company = current_company()
        if not self.company:
            frappe.throw(_("Company is required."), frappe.ValidationError)
