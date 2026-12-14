from frappe.model.document import Document


class SalesCaptureReceipt(Document):
    """Remembers one accepted capture for 7 days so a retry returns the same answer."""
