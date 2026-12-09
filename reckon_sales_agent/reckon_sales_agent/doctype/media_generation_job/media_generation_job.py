import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.approval import JOB_STATUSES, can_move_job
from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class MediaGenerationJob(Document):
    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.status not in JOB_STATUSES:
            frappe.throw(_("Unknown job status."))
        same_company(self, "Media Generation Job", self.parent_job, _("The carousel job"))
        same_company(self, "Media Asset", self.asset, _("The asset"))
        same_company(self, "Media Asset", self.source_asset, _("The source asset"))
        same_company(self, "Media Processing Job", self.processing_job, _("The storage job"))
        if not self.is_new():
            before = self.get_db_value("status")
            if not can_move_job(before, self.status):
                frappe.throw(_("This job cannot move from {0} to {1}.").format(before, self.status))
