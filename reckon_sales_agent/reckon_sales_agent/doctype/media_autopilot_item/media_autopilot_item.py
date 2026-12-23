import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.autopilot_rules import ITEM_STATUSES
from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class MediaAutopilotItem(Document):
    """One post autopilot works on: one per Company, day and slot (the key is the record's name)."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.status not in ITEM_STATUSES:
            frappe.throw(_("Unknown status."))
        for doctype, value in (("Media Generation Job", self.job), ("Media Asset", self.asset),
                               ("Media Publication", self.facebook_publication),
                               ("Media Publication", self.linkedin_publication)):
            if value:
                same_company(self, doctype, value, _(doctype))
