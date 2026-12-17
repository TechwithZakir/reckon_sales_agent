import frappe
from frappe import _
from frappe.model.document import Document

# A message activity record is written by the sending and inbox services. These fields tie it to something real.
IDENTIFYING = ("campaign", "member", "message", "provider_message_id", "idempotency_key", "detail")
FORM_SAVE = "frappe.desk.form.save.savedocs"


def is_blank_form_save(doc, cmd):
    """True when someone saved an empty record by hand in the desk form (Select fields always hold a first option,
    so the type alone cannot tell). Records made by the services never come through the form save."""
    if cmd != FORM_SAVE:
        return False
    return not any((doc.get(f) or "").strip() for f in IDENTIFYING)


class SalesCommunicationEvent(Document):
    def validate(self):
        if is_blank_form_save(self, (frappe.form_dict or {}).get("cmd")):
            frappe.throw(_("A message activity record needs a campaign, person or message. These records are created automatically."))
