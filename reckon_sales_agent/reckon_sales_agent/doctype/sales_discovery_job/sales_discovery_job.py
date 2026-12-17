import frappe
from frappe import _
from frappe.model.document import Document

# A background task is queued by the app. These fields tie it to something real.
IDENTIFYING = ("discovery_campaign", "reference_name", "idempotency_key")
FORM_SAVE = "frappe.desk.form.save.savedocs"


def is_blank_form_save(doc, cmd):
    """True when someone saved an empty task by hand in the desk form (Select fields always hold a first option)."""
    if cmd != FORM_SAVE:
        return False
    return not any((doc.get(f) or "").strip() for f in IDENTIFYING)


class SalesDiscoveryJob(Document):
    def validate(self):
        if is_blank_form_save(self, (frappe.form_dict or {}).get("cmd")):
            frappe.throw(_("A background task needs a campaign or a reference. These tasks are created automatically."))
