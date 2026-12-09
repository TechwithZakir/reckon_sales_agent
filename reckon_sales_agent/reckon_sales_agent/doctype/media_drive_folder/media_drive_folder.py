"""A Drive folder the app created or was given, by canonical Drive ID. Names are display only."""

import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.tenant import current_company, is_system_actor


class MediaDriveFolder(Document):
    def before_validate(self):
        if not self.company and not is_system_actor():
            self.company = current_company()
        if not self.company:
            frappe.throw(_("Company is required."), frappe.ValidationError)

    def validate(self):
        if self.connection and frappe.db.get_value("Media Storage Connection", self.connection, "company") != self.company:
            frappe.throw(_("The connection belongs to another Company."), frappe.PermissionError)
