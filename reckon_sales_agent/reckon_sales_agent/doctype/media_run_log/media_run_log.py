import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class MediaRunLog(Document):
    """One step of a media job's run log. Written only by the server, never edited, always in the job's own Company."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.run_name:
            if self.run_doctype not in ("Media Generation Job", "Video Generation Job"):
                frappe.throw(_("Choose the kind of job."), frappe.ValidationError)
            same_company(self, self.run_doctype, self.run_name, _("The job"))
        if not self.is_new():
            frappe.throw(_("A run log step cannot be changed."), frappe.PermissionError)
        if (self.cost_usd or 0) < 0 or (self.input_tokens or 0) < 0 or (self.output_tokens or 0) < 0:
            frappe.throw(_("A cost or token count cannot be negative."), frappe.ValidationError)
