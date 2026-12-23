import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.autopilot_rules import MAX_POSTS_PER_DAY
from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class MediaAutopilotSetting(Document):
    """The Company's one autopilot setting. Written by the autopilot service only (managers, through its API)."""

    def autoname(self):
        resolve_company(self)
        self.name = self.company

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if not 1 <= int(self.posts_per_day or 1) <= MAX_POSTS_PER_DAY:
            frappe.throw(_("Choose 1, 2 or 3 posts a day."))
        for account in (self.facebook_account, self.linkedin_account):
            if account:
                same_company(self, "Sales Social Account", account, _("The account"))
