import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company

ALLOWED = {"Reserved": {"Reconciled", "Released"}, "Reconciled": set(), "Released": set()}

class MediaGenerationUsage(Document):
    def before_validate(self):
        resolve_company(self)

    def validate(self):
        same_company(self, "Media Generation Job", self.job, _("The job"))
        if (self.estimated_cost or 0) < 0 or (self.actual_cost or 0) < 0:
            frappe.throw(_("A cost cannot be negative."))
        if not self.is_new():
            before = self.get_db_value("status")
            if before != self.status and self.status not in ALLOWED.get(before, set()):
                frappe.throw(_("This usage record cannot move from {0} to {1}.").format(before, self.status))
