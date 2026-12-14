from frappe.model.document import Document


class SalesExtensionToken(Document):
    """One extension token: only a hash of the secret is stored; the service creates and changes it."""
