from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class ContentIdea(Document):
    """A post idea. Company-owned."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        same_company(self, "Content Item", self.item, _("The post"))
        same_company(self, "Sales Campaign", self.campaign, _("The campaign"))
