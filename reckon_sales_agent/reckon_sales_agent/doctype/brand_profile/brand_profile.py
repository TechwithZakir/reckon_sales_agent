import frappe
from frappe import _
from frappe.model.document import Document
from pydantic import ValidationError

from reckon_sales_agent.media.brand import BrandRules
from reckon_sales_agent.media.doc_guards import resolve_company


def _lines(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]

class BrandProfile(Document):
    def autoname(self):
        resolve_company(self)
        self.name = self.company

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        try:
            BrandRules(colours=_lines(self.colours), tone=self.tone or "", logo_required=bool(self.logo_required),
                       logo_drive_file_id=self.logo_drive_file_id or "")
        except ValidationError as exc:
            frappe.throw(_("Check the brand colours and logo reference: {0}").format(exc.errors()[0]["msg"]))
        if (self.monthly_media_budget or 0) < 0:
            frappe.throw(_("The budget cannot be negative."))
