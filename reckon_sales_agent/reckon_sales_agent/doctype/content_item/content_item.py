import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.content_studio.workflow import ITEM_STATUSES, can_move_item
from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class ContentItem(Document):
    """One post idea written for one or more channels. Company-owned. Holds no picture or video: the Content Variants
    name Media Assets, and the files stay in the Company's Google Drive. Rows are written by the content service."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.status not in ITEM_STATUSES:
            frappe.throw(_("Unknown post status."))
        before = None if self.is_new() else self.get_db_value("status")
        if before and not can_move_item(before, self.status):
            frappe.throw(_("This post cannot change from {0} to {1}.").format(before, self.status))
        for doctype, name, label in (("Content Idea", self.idea, _("The idea")), ("Content Template", self.template, _("The template")),
                                     ("Sales Campaign", self.campaign, _("The campaign"))):
            same_company(self, doctype, name, label)
        if self.status in ("Approved", "Scheduled", "Publishing", "Published") and not (self.approved_by and self.fingerprint):
            frappe.throw(_("A post needs an approval before it can be {0}.").format(_(self.status).lower()))
