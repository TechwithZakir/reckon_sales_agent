import frappe
from frappe.model.document import Document


class SalesChatMessage(Document):
    """A message in a conversation (customer, agent, assistant, private note or activity line). Written by
    ``reckon_sales_agent.conversations`` (intake and messages); never edited by hand."""

    def validate(self):
        # The old ``text`` and the new ``body_text`` are kept in step so old and new code read the same words.
        if self.body_text and not self.text:
            self.text = self.body_text
        elif self.text and not self.body_text:
            self.body_text = self.text
        if self.message_type == "Note":
            self.private = 1
            self.direction = None
        elif self.private:
            frappe.throw("Only a private note can be private.")
        if self.message_type in ("Note", "Activity") and self.delivery_status in ("Queued", "Sent", "Delivered"):
            frappe.throw("A note or a system line is never sent to the customer.")
        if not self.is_new() and self.get_doc_before_save() and self.get_doc_before_save().delivery_status in (
                "Sent", "Delivered", "Read") and self.has_value_changed("body_text"):
            frappe.throw("A message that was sent cannot be edited.")
