import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.approval import STATUSES, can_move
from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class MediaAssetRevision(Document):
    def autoname(self):
        resolve_company(self)
        self.name = f"{self.asset}-R{int(self.revision):03d}"     # one row per asset and version: duplicates fail

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        same_company(self, "Media Asset", self.asset, _("The asset"))
        if self.approval_status not in STATUSES:
            frappe.throw(_("Unknown approval status."))
        if not self.is_new():
            for field in ("drive_file_id", "checksum_sha256"):
                old = self.get_db_value(field)
                if old and old != self.get(field):
                    frappe.throw(_("A saved version cannot be changed. Create a new version instead."))
            before = self.get_db_value("approval_status")
            if before != self.approval_status and not can_move(before, self.approval_status):
                frappe.throw(_("This version cannot move from {0} to {1}.").format(before, self.approval_status))
        if self.approval_status == "approved":
            if self.quality_status == "failed":
                frappe.throw(_("A version that failed its automatic checks cannot be approved."))
            if not (self.drive_file_id and self.approved_by and self.approved_on):
                frappe.throw(_("An approved version needs its Drive file and who approved it."))
            if not frappe.db.exists("Media Approval", {"asset": self.asset, "revision": self.revision,
                                                       "decision": "approve", "company": self.company}):
                frappe.throw(_("There is no approval record for this version."))
