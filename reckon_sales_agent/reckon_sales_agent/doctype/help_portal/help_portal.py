import frappe
from frappe.model.document import Document


class HelpPortal(Document):
    """Help Portal (CA4). The slug is the public address, so it is unique on the whole site and never a reserved word."""

    def validate(self):
        from reckon_sales_agent.conversations.helpcenter.portals import valid_portal_slug

        self.title = " ".join((self.title or "").split())
        self.slug = (self.slug or "").strip().lower()
        if not self.title:
            frappe.throw("Give the help center a name.")
        if not valid_portal_slug(self.slug):
            frappe.throw("The address can use lower-case letters, numbers and single dashes (3 to 40 characters), and some "
                         "words are kept for the system. Please choose another.")
        other = frappe.get_all("Help Portal", filters={"slug": self.slug}, pluck="name", limit=2)
        if any(name != self.name for name in other):
            frappe.throw("That address is already used. Please choose another.", frappe.DuplicateEntryError)
        if self.custom_domain:
            self.custom_domain = self.custom_domain.strip().lower().removeprefix("https://").split("/")[0]
            taken = frappe.get_all("Help Portal", filters={"custom_domain": self.custom_domain}, pluck="name", limit=2)
            if any(name != self.name for name in taken):
                frappe.throw("That domain is already used by another help center.", frappe.DuplicateEntryError)
