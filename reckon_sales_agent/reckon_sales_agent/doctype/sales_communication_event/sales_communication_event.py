import frappe
from frappe import _
from frappe.model.document import Document


class SalesCommunicationEvent(Document):
    def validate(self):
        # Events are written by the sending and inbox services. A blank one made by hand is meaningless noise.
        if not (self.event_type or "").strip():
            frappe.throw(_("A message activity record needs an event type. These records are created automatically."))
