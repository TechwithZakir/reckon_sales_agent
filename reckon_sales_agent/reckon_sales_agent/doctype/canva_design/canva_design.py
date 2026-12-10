import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company

STATUSES = ("open", "exporting", "exported", "failed", "expired")


class CanvaDesign(Document):
    """A Canva design made from one approved picture version. Holds the design id only: no link, no token, no file.
    Many per Company (no ``unique``)."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        same_company(self, "Media Asset", self.source_asset, _("The picture"))
        if self.status not in STATUSES:
            frappe.throw(_("Unknown design status."))
