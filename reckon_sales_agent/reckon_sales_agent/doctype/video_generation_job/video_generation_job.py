import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company
from reckon_sales_agent.media.video.state import STATUSES, can_move


class VideoGenerationJob(Document):
    """One short video: storyboard, cost lines and pipeline status. Holds metadata and Drive references only."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.status not in STATUSES:
            frappe.throw(_("Unknown job status."))
        same_company(self, "Media Processing Job", self.processing_job, _("The storage job"))
        same_company(self, "Media Generation Job", self.media_job, _("The review job"))
        same_company(self, "Media Asset", self.asset, _("The asset"))
        if not self.is_new():
            before = self.get_db_value("status")
            if not can_move(before, self.status):
                frappe.throw(_("This job cannot move from {0} to {1}.").format(before, self.status))
