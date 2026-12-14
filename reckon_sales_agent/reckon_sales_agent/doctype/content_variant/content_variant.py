import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.content_studio.channel_rules import CHANNELS
from reckon_sales_agent.content_studio.workflow import VARIANT_STATUSES
from reckon_sales_agent.media.doc_guards import resolve_company, same_company


class ContentVariant(Document):
    """One channel's version of a Content Item. Company-owned. Names pictures by Media Asset and version only."""

    def before_validate(self):
        if self.item and not self.company:
            self.company = frappe.db.get_value("Content Item", self.item, "company")
        resolve_company(self)

    def validate(self):
        if self.channel not in CHANNELS:
            frappe.throw(_("Choose where to post from the list."))
        if self.status not in VARIANT_STATUSES:
            frappe.throw(_("Unknown post status."))
        same_company(self, "Content Item", self.item, _("The post"))
        if self.account:
            same_company(self, "Sales Social Account", self.account, _("The account"))
