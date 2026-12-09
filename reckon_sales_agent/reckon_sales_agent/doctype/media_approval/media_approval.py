import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class MediaApproval(Document):
    """Append-only record of who decided which version of which asset, and when."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        same_company(self, "Media Asset", self.asset, _("The asset"))
        if not frappe.db.exists("Media Asset Revision", {"asset": self.asset, "revision": self.revision,
                                                         "company": self.company}):
            frappe.throw(_("That version does not exist."))
        if not self.is_new():
            frappe.throw(_("An approval record cannot be changed."))

    def autoname(self):
        resolve_company(self)
        self.name = f"{self.asset}-R{int(self.revision):03d}-D"   # one decision per version: a second one fails

    def on_trash(self):
        frappe.throw(_("An approval record cannot be deleted."))
