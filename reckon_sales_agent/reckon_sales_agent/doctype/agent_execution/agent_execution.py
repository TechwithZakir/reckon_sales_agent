"""One run of the agents for one Company. The runtime owns every field; people read it and cancel through the API."""

import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.runtime.state import STATUS_LABELS_TO_STATE, can_move
from reckon_sales_agent.tenant import protect_fields

# Written only by the execution service (as the system); a tenant user's form or API save cannot change them.
SERVER_FIELDS = ("requested_by", "status", "trace_id", "thread_ref", "heartbeat", "started_on", "finished_on",
                 "iteration_count", "run_count", "cancel_requested", "error_summary", "summary", "estimated_cost",
                 "actual_cost", "budget_limit", "approval_action", "approval_fingerprint", "approval_expires",
                 "decided_by", "pending_decision", "plan", "idempotency_key", "campaign_id", "objective", "company")


class AgentExecution(Document):
    def validate(self):
        # Company is validated and immutable through the platform tenant hook (validate_company_document).
        if not self.is_new():
            before = STATUS_LABELS_TO_STATE.get(self.get_db_value("status"))
            after = STATUS_LABELS_TO_STATE.get(self.status)
            if before and after and not can_move(before, after):
                frappe.throw(_("A run cannot go from {0} to {1}.").format(self.get_db_value("status"), self.status))
            protect_fields(self, [f for f in SERVER_FIELDS if f != "company"])

    def on_trash(self):
        frappe.throw(_("Runs are kept as an audit trail and cannot be deleted."))
