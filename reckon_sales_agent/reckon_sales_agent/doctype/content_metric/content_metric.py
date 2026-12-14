import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company

COUNTS = ("impressions", "reach", "likes", "comments", "shares", "clicks", "saves", "video_views")


class ContentMetric(Document):
    """One snapshot of a post's numbers. Named by (Company, variant, captured_at, source) so a repeat import updates the
    same row (see ``content_studio.metrics.metric_key``). Written only by the server (API import, channel fetch)."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        for field in COUNTS:
            if (self.get(field) or 0) < 0:
                frappe.throw(_("{0} cannot be negative.").format(_(field.replace("_", " ").capitalize())))
