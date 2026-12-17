import frappe
from frappe import _
from frappe.model.document import Document


class SalesDiscoveryJob(Document):
    def validate(self):
        # Background tasks are queued by the app. A blank one made by hand does nothing and clutters the list.
        if not (self.job_type or "").strip():
            frappe.throw(_("A background task needs a task type. These records are created automatically."))
