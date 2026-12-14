import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company
from reckon_sales_agent.media.publishing.states import STATUSES, can_move


class MediaPublication(Document):
    """One planned or finished post of one approved picture version on one channel. Company-owned. Holds no file and
    no token: the picture stays in the Company's Google Drive. Rows are written by the publishing service only."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        same_company(self, "Media Asset", self.asset, _("The picture"))
        if self.account:
            same_company(self, "Sales Social Account", self.account, _("The account"))
        if self.status not in STATUSES:
            frappe.throw(_("Unknown post status."))
        before = self.get_doc_before_save()
        if before and before.status != self.status and not can_move(before.status, self.status):
            frappe.throw(_("This post cannot change from {0} to {1}.").format(before.status, self.status))
        if before and self.revision != before.revision:
            frappe.throw(_("The picture version of a post cannot be changed."))
