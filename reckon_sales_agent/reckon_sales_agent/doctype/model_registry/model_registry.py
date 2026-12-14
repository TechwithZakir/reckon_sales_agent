import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.providers.media.registry import CAPABILITIES, TIERS, UNIT_FOR


class ModelRegistry(Document):
    """Platform reference data (no Company). Only a System Manager edits it."""

    def validate(self):
        if self.tier not in TIERS:
            frappe.throw(_("Choose economy, standard or premium."))
        self.capability = (self.capability or "image").strip().lower()
        if self.capability not in CAPABILITIES:
            frappe.throw(_("Choose image, video, voice or transcription."))
        self.unit = self.unit or UNIT_FOR[self.capability]
        self.provider = (self.provider or "").strip().lower()
        if (self.price_per_image or 0) < 0 or (self.unit_price or 0) < 0:
            frappe.throw(_("The price cannot be negative."))
        if self.capability == "image" and not (self.price_per_image or self.unit_price) and self.provider != "fake":
            frappe.throw(_("Enter the price per image."))
        if self.capability != "image" and not (self.unit_price or 0) and self.provider != "fake":
            frappe.throw(_("Enter the price per unit."))
        clash = frappe.db.exists("Model Registry", {"provider": self.provider, "model": self.model,
                                                    "capability": self.capability, "name": ["!=", self.name]})
        if clash:
            frappe.throw(_("This model is already in the registry."))
