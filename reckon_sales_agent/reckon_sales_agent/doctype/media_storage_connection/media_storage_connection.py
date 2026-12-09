"""One Google Drive connection per Company. Holds credentials (encrypted Password fields) and the root folder ID.

Tenant users never edit this record: the Drive API in ``api_v1_drive`` writes it as the system after resolving the
Company on the server. Tokens are permlevel 1 (System Manager only) and are never returned by any API.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.tenant import current_company, is_system_actor


class MediaStorageConnection(Document):
    def before_validate(self):
        if not self.company and not is_system_actor():
            self.company = current_company()
        if not self.company:
            frappe.throw(_("Company is required."), frappe.ValidationError)
