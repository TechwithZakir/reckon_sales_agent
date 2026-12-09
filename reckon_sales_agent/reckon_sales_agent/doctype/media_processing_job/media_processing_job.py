"""Persisted state of a media job's temporary-file and Drive stages. Never holds media bytes, paths or tokens."""

import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.storage.schema import STATES, can_transition
from reckon_sales_agent.storage.workspace import safe_file_name
from reckon_sales_agent.tenant import current_company, is_system_actor


class MediaProcessingJob(Document):
    def before_validate(self):
        if not self.company and not is_system_actor():
            self.company = current_company()
        if not self.company:
            frappe.throw(_("Company is required."), frappe.ValidationError)

    def validate(self):
        if self.status not in STATES:
            frappe.throw(_("Unknown job status."))
        if self.temp_file:
            safe_file_name(self.temp_file)                 # a name inside the workspace, never a path
        if self.connection and frappe.db.get_value("Media Storage Connection", self.connection, "company") != self.company:
            frappe.throw(_("The connection belongs to another Company."), frappe.PermissionError)
        if not self.is_new():
            before = self.get_db_value("status")
            if before != self.status and not can_transition(before, self.status, self.get_db_value("failed_at_state")):
                frappe.throw(_("This job cannot move from {0} to {1}.").format(before, self.status))
        if self.status == "COMPLETED" and not (self.drive_verified and self.output_drive_file_id):
            frappe.throw(_("A job is complete only when its file is verified in Google Drive."))
