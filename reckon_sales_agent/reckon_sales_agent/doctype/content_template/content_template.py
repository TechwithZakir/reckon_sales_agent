import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company


class ContentTemplate(Document):
    """A saved caption, post or week template. Company-owned."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.kind not in ("caption", "post", "week"):
            frappe.throw(_("Choose caption, post or week."))
