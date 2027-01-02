import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent import prospect_rules
from reckon_sales_agent.discovery.normalize import (
    normalize_domain,
    normalize_email,
    normalize_name,
    normalize_phone,
)
from reckon_sales_agent.tenant import protect_fields

PROTECTED = (
    "review_status", "qualification_status", "fit_score", "buying_signal_score", "evidence_confidence",
    "contactability", "research_status", "latest_research", "latest_qualification", "crm_organization",
    "crm_lead", "merged_into", "possible_duplicate_of", "source_connector", "source_type", "external_id",
    "source_url", "provenance_json", "retention_until", "first_seen", "last_seen",
    "ai_fit_score", "deal_probability", "identity_confidence", "search_confirmed", "sources_seen", "identity_notes", "auto_approved", "rating", "review_count", "social_profiles",
    "previous_buying_score", "signal_checked_on", "signal_seen",
    "crm_readiness", "crm_score", "readiness_reason", "campaigns_count", "messages_sent", "messages_opened",
    "messages_clicked", "replies_count", "engagement_checked_on",
)


class SalesProspect(Document):
    def validate(self):
        protect_fields(self, PROTECTED, {"review_status": "Pending", "source_type": "manual",
                                         "provenance_json": '{"manual": {"source": "user"}}'})
        for value in (self.business_name, self.contact_name):
            problem = prospect_rules.check_name(value)
            if problem == prospect_rules.NAME_LONG:
                frappe.throw(_(problem).format(prospect_rules.NAME_LIMIT, len(str(value).strip())))
            if problem:
                frappe.throw(_(problem))
        if self.website:
            if prospect_rules.check_website(self.website):
                frappe.throw(_(prospect_rules.WEBSITE_SCHEME))
            website = self.website.strip()
            if "://" not in website:
                website = "https://" + website
            self.website = website
        if self.email:
            # An address that does not look right is refused, not silently erased.
            cleaned = normalize_email(self.email)
            if not cleaned:
                frappe.throw(_(prospect_rules.EMAIL_BAD))
            self.email = cleaned
        self.domain = normalize_domain(self.website) or None
        self.normalized_name = normalize_name(self.business_name)
        self.normalized_phone = normalize_phone(self.phone) or None
