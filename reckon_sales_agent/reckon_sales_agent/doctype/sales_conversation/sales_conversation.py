import frappe
from frappe.model.document import Document

from reckon_sales_agent.tenant import protect_fields

# Filled by the server only (services, intake, cron). A tenant user saving the form cannot change them.
SYSTEM = ("company", "prospect", "title", "last_channel", "last_inbound_at", "handoff_reason", "resolved_on",
          "display_id", "inbox", "last_activity_at", "last_message_preview", "first_reply_at", "waiting_since",
          "sla_policy", "sla_first_response_due", "sla_resolution_due", "sla_state", "labels_text", "unread_for_agent",
          "source_channel_ref", "csat_state", "resolved_by", "visitor_session", "snoozed_until", "status", "priority",
          "assigned_to", "team")


class SalesConversation(Document):
    """A conversation between the Company and one contact on one inbox: who answers it, its status, labels, SLA and how
    much the AI may do. Changes go through ``reckon_sales_agent.conversations.service`` (permission checked, audited)."""

    def validate(self):
        if not self.flags.ignore_permissions:
            protect_fields(self, SYSTEM)
        if self.is_new() and not self.display_id and self.company and not self.flags.ignore_permissions:
            frappe.throw("Conversations are created by incoming messages.", frappe.PermissionError)
