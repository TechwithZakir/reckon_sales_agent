import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.approval import STATUSES, can_move
from reckon_sales_agent.media.doc_guards import resolve_company


class MediaAsset(Document):
    """Metadata for a picture kept in the company's Google Drive. Never holds the picture."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.approval_status not in STATUSES:
            frappe.throw(_("Unknown approval status."))
        if not self.is_new():
            before = self.get_db_value("approval_status")
            if before != self.approval_status and not can_move(before, self.approval_status):
                frappe.throw(_("This picture cannot move from {0} to {1}.").format(before, self.approval_status))
        if self.approval_status == "approved" and not self.drive_file_id:
            frappe.throw(_("A picture is approved only once it is saved in Google Drive."))
