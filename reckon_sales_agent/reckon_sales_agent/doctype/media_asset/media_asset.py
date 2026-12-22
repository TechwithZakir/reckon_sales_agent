import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.approval import STATUSES, can_move
from reckon_sales_agent.media.doc_guards import resolve_company


class MediaAsset(Document):
    """Metadata for a picture kept in the company's Google Drive. Never holds the picture."""

    def onload(self):
        """Show a real size when the asset row has none (older video assets): read it from the current version."""
        if not self.file_size and not self.is_new():
            self.file_size = size_from_revision(self.name, self.current_revision)

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.approval_status not in STATUSES:
            frappe.throw(_("Unknown approval status."))
        if not self.is_new():
            before = self.get_db_value("approval_status")
            if before != self.approval_status and not can_move(before, self.approval_status):
                frappe.throw(_("This picture cannot move from {0} to {1}.").format(before, self.approval_status))
        if self.approval_status == "approved" and not self.drive_file_id:
            frappe.throw(_("A picture is approved only once it is saved in Google Drive."))


def size_from_revision(asset: str, revision) -> int:
    """The byte size the current version recorded when it was made (0 when none was)."""
    try:
        value = frappe.db.get_value("Media Asset Revision", {"asset": asset, "revision": revision}, "size_bytes")
    except Exception:  # noqa: BLE001 - a display helper must never stop the form from opening
        return 0
    return int(value or 0)
