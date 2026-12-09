import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.providers.media.registry import TIERS


class ModelRegistry(Document):
    """Platform reference data (no Company). Only a System Manager edits it."""

    def validate(self):
        if self.tier not in TIERS:
            frappe.throw(_("Choose economy, standard or premium."))
        if (self.price_per_image or 0) < 0:
            frappe.throw(_("The price cannot be negative."))
        clash = frappe.db.exists("Model Registry", {"provider": self.provider, "model": self.model,
                                                    "name": ["!=", self.name]})
        if clash:
            frappe.throw(_("This model is already in the registry."))
