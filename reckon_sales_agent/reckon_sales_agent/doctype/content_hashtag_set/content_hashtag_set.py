from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company


class ContentHashtagSet(Document):
    """A saved group of hashtags. Company-owned."""

    def before_validate(self):
        resolve_company(self)
